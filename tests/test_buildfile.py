"""Parser behaviour against the mkifs grammar documented for QNX SDP 8.0."""

from __future__ import annotations

import os
import unittest

from tests.support import BOOT, TempDirCase, file, wrap

from bootlens.buildfile import BuildfileParser, parse_modifiers, parse_script, strip_comment


class CommentTests(unittest.TestCase):
    def test_comment_needs_preceding_space(self):
        self.assertEqual(strip_comment("libc.so # trailing"), "libc.so ")
        self.assertEqual(strip_comment("# whole line"), "")
        self.assertEqual(strip_comment("libc.so#1"), "libc.so#1")

    def test_comment_inside_quotes_is_kept(self):
        self.assertIn("#", strip_comment('[perms=755] "a # b"'))


class AttributeTests(unittest.TestCase):
    def setUp(self):
        self.parser = BuildfileParser()

    def test_sticky_attribute_applies_to_following_files(self):
        image = self.parser.parse_text("[perms=755]\nslogger2\ndevc-con\n")
        self.assertEqual([entry.attrs.get("perms") for entry in image.entries], ["755", "755"])

    def test_inline_attribute_wins_over_sticky(self):
        image = self.parser.parse_text("[perms=777]\nslogger2\n[perms=700] devc-con\n")
        self.assertEqual(image.entries[0].attrs["perms"], "777")
        self.assertEqual(image.entries[1].attrs["perms"], "700")

    def test_boolean_attributes_normalise_sign(self):
        image = self.parser.parse_text("[+raw] app\n[-raw] lib\n")
        self.assertTrue(image.entries[0].booleans["raw"])
        self.assertFalse(image.entries[1].booleans["raw"])

    def test_invalid_attribute_is_reported(self):
        image = self.parser.parse_text("[bogus] app\n")
        self.assertEqual(len(image.diagnostics), 1)
        self.assertIn("bogus", image.diagnostics[0].message)

    def test_variables_expand_from_environment(self):
        parser = BuildfileParser(env={"MYDIR": "/opt/app"})
        image = parser.parse_text("[prefix=]\n$MYDIR/tool\n")
        self.assertEqual(image.entries[0].host, "/opt/app/tool")


class TargetPathTests(unittest.TestCase):
    def test_default_prefix_for_bootable_image(self):
        image = BuildfileParser().parse_text(BOOT + "\nlibc.so\ndevc-ser8250\n")
        self.assertEqual(image.prefix, "proc/boot")
        self.assertEqual([entry.target for entry in image.payload_entries()],
                         ["/proc/boot/libc.so", "/proc/boot/devc-ser8250"])

    def test_mount_and_empty_prefix(self):
        text = BOOT.replace("[image=0x80000]", '[image=0x80000]\n[prefix=""]\n[mount="/ifs"]')
        image = BuildfileParser().parse_text(text + "\nlibc.so\n")
        self.assertEqual(image.prefix, "")
        self.assertEqual(image.mount, "/ifs")
        self.assertEqual(image.payload_entries()[0].target, "/ifs/libc.so")

    def test_absolute_target_is_not_prefixed(self):
        image = BuildfileParser().parse_text(BOOT + "\n/usr/bin/tool=/bin/tool\n")
        self.assertEqual(image.payload_entries()[0].target, "/usr/bin/tool")

    def test_single_path_entry_uses_basename(self):
        image = BuildfileParser().parse_text(BOOT + "\n/opt/build/libfoo.so\n")
        self.assertEqual(image.payload_entries()[0].target, "/proc/boot/libfoo.so")


class InlineFileTests(unittest.TestCase):
    def test_inline_content_is_kept_verbatim(self):
        text = BOOT + '\n[type=file] /etc/note = {\n# not a buildfile comment\nkey=value\n}\n'
        image = BuildfileParser().parse_text(text)
        entry = image.payload_entries()[0]
        self.assertEqual(entry.kind, "inline")
        self.assertIn("# not a buildfile comment", entry.content)
        self.assertIn("key=value", entry.content)

    def test_unclosed_inline_file_is_reported(self):
        image = BuildfileParser().parse_text(BOOT + "\n/etc/x = {\nline\n")
        self.assertTrue(any("not closed" in diag.message for diag in image.diagnostics))

    def test_line_continuation_joins_attributes(self):
        image = BuildfileParser().parse_text(BOOT + "\n[perms=755 \\\n uid=0] app\n")
        self.assertEqual(image.payload_entries()[0].attrs.get("perms"), "755")
        self.assertEqual(image.payload_entries()[0].attrs.get("uid"), "0")


class BootstrapTests(unittest.TestCase):
    def test_bootstrap_fields(self):
        image = BuildfileParser().parse_text(BOOT)
        boot = image.bootfiles[0]
        self.assertEqual(boot.startup[0], "startup-x86_64")
        self.assertEqual(boot.kernel[0], "procnto-smp-instr")
        self.assertEqual(boot.env["PATH"], "/proc/boot:/bin")

    def test_module_attribute_on_kernel_line(self):
        text = BOOT.replace("procnto-smp-instr -v", "[module=contextid] procnto-smp-instr -v")
        image = BuildfileParser().parse_text(text)
        self.assertEqual(image.bootfiles[0].kernel[0], "procnto-smp-instr")

    def test_bootfile_detected_from_virtual_attribute(self):
        image = BuildfileParser().parse_text(BOOT)
        self.assertTrue(image.entries[0].is_bootfile)


class ScriptParsingTests(unittest.TestCase):
    def test_modifiers(self):
        modifier = parse_modifiers("pri=20f cpu=2 +session argv0=/proc/boot/x")
        self.assertEqual(modifier.pri, 20)
        self.assertEqual(modifier.policy, "f")
        self.assertEqual(modifier.cpu, 2)
        self.assertTrue(modifier.session)
        self.assertEqual(modifier.argv0, "/proc/boot/x")

    def test_sticky_modifier_applies_to_later_lines(self):
        commands = parse_script("[pri=12]\nfoo &\nbar\n", "test", 1)
        self.assertEqual([command.modifiers.pri for command in commands], [12, 12])

    def test_inline_modifier_does_not_leak(self):
        commands = parse_script("[pri=12] foo\nbar\n", "test", 1)
        self.assertEqual([command.modifiers.pri for command in commands], [12, None])

    def test_background_and_env_lines(self):
        commands = parse_script("SYSNAME=nto\nslogger2 &\n", "test", 1)
        self.assertEqual(commands[0].env_assignment, "SYSNAME=nto")
        self.assertTrue(commands[1].background)
        self.assertEqual(commands[1].argv, ["slogger2"])

    def test_internal_commands(self):
        commands = parse_script("waitfor /dev/ser1 4\nreopen /dev/ser1\n"
                                "display_msg hello\nprocmgr_symlink a b\n", "test", 1)
        self.assertEqual([command.internal for command in commands],
                         ["waitfor", "reopen", "display_msg", "procmgr_symlink"])

    def test_external_modifier_turns_waitfor_into_utility(self):
        commands = parse_script("[+external] waitfor /dev/ser1 2\n", "test", 1)
        self.assertIsNone(commands[0].internal)

    def test_wait_time_defaults(self):
        from bootlens.analysis import build_plan
        image = BuildfileParser().parse_text(wrap("waitfor /dev/ser1\nreopen /dev/ser1"))
        plan = build_plan(image)
        waits = [step for step in plan.steps if step.wait_path]
        self.assertEqual(waits[0].wait_seconds, 5.0)
        self.assertEqual(waits[1].wait_seconds, 5.0)

    def test_line_numbers_point_into_the_buildfile(self):
        text = wrap("slogger2 &")
        image = BuildfileParser().parse_text(text)
        command = image.commands[0]
        self.assertEqual(text.splitlines()[command.line - 1].strip(), "slogger2 &")


class FileModeTests(TempDirCase):
    def test_external_script_source_is_the_script_file(self):
        script = self.write("startup.sh", "[pri=12] slogger2 &\n")
        build = self.write("board.build", BOOT + "\n[+script] startup.sh\n")
        image = BuildfileParser().parse(build)
        self.assertEqual(image.scripts[0].commands[0].source, script)
        self.assertEqual(image.scripts[0].commands[0].line, 1)

    def test_include_fragment_is_parsed(self):
        self.write("frag/list.inc", "[perms=755] devc-ser8250\ndemo-app\n")
        build = self.write("board.build", BOOT + "\n[+include] frag/list.inc\n")
        image = BuildfileParser().parse(build)
        self.assertEqual([entry.name for entry in image.payload_entries()],
                         ["devc-ser8250", "demo-app"])

    def test_missing_include_is_reported_not_raised(self):
        build = self.write("board.build", BOOT + "\n[+include] nowhere.build\n")
        image = BuildfileParser().parse(build)
        self.assertTrue(any("not found" in diag.message for diag in image.diagnostics))

    def test_directory_target_without_buildfile_raises(self):
        from bootlens.buildfile import BuildfileError, load
        with self.assertRaises(BuildfileError):
            load(self.tmp)


class SampleParsingTests(unittest.TestCase):
    def test_every_sample_parses_without_diagnostics(self):
        from tests.support import SAMPLES
        from bootlens.buildfile import iter_buildfiles
        for path in iter_buildfiles(SAMPLES):
            image = BuildfileParser().parse(path)
            self.assertTrue(image.scripts, "%s has no script" % path)
            self.assertFalse(image.diagnostics, "%s: %s" % (path, image.diagnostics))

    def test_sample_external_script_builds_three_commands(self):
        from tests.support import SAMPLES
        image = BuildfileParser().parse(os.path.join(SAMPLES, "external-script", "board.build"))
        self.assertEqual(len(image.commands), 3)
        self.assertTrue(image.commands[0].source.endswith("startup.sh"))
        self.assertEqual([entry.name for entry in image.payload_entries()],
                         ["ldqnx-64.so.2", "libc.so", "libm.so", "slogger2",
                          "devc-ser8250", "demo-app", "startup.sh"])


if __name__ == "__main__":
    unittest.main()
