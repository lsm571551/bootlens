"""Parser for QNX SDP 8.0 ``mkifs`` buildfiles.

mkifs buildfiles are small but full of context: attributes can be attached to a
single file or made sticky for everything that follows, inline files carry
braces that mkifs does not parse, variables come from the environment, and the
bootstrap file is itself a mini command language.  This module turns all of it
into the dataclasses in :mod:`bootlens.model` while keeping the original
``(file, line)`` of every object so findings point at real source lines.

The grammar implemented here follows the QNX SDP 8.0 Utilities Reference entry
for ``mkifs`` and the "OS Image Buildfiles" chapter of Building Embedded
Systems (see ``docs/QNX_REFERENCES.md``).
"""

from __future__ import annotations

import os
import re
import shlex
from typing import Dict, Iterable, List, Optional, Tuple

from . import qnx
from .model import Bootfile, Command, Diagnostic, Entry, Image, Modifier, ScriptFile

INLINE_OPEN = re.compile(r"^(?P<name>.+?)\s*=\s*\{\s*$")
ENV_ASSIGN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
ATTRIBUTE_KEYS = {
    "prefix", "mount", "image", "ram", "compress", "autoso", "big_pages",
    "pagesizes", "bigendian", "dupignore", "search", "cd", "virtual",
    "physical", "module", "filter", "chain",
}


class BuildfileError(Exception):
    """Raised when a buildfile cannot be read at all."""


def strip_comment(line: str) -> str:
    """Remove a ``#`` comment.

    mkifs requires whitespace before the ``#``, so a ``#`` inside a file name or
    a value is preserved.  Quotes are respected.
    """
    quote = ""
    for index, char in enumerate(line):
        if quote:
            if char == quote:
                quote = ""
            continue
        if char in ("'", '"'):
            quote = char
            continue
        if char == "#" and (index == 0 or line[index - 1].isspace()):
            return line[:index]
    return line


def split_attribute(text: str) -> Tuple[Optional[str], str]:
    """Split a leading ``[...]`` attribute group from the rest of a line."""
    stripped = text.lstrip()
    lead = len(text) - len(stripped)
    if not stripped.startswith("["):
        return None, text
    quote = ""
    index = 1
    while index < len(stripped):
        char = stripped[index]
        if quote:
            if char == quote:
                quote = ""
        elif char in ("'", '"'):
            quote = char
        elif char == "\\":
            index += 2
            continue
        elif char == "]":
            return stripped[1:index], text[lead + index + 1:]
        index += 1
    return None, text


def expand_variables(text: str, env: Dict[str, str]) -> str:
    """Expand ``$NAME`` and ``${NAME}`` using the environment mkifs sees."""

    def replace(match: "re.Match[str]") -> str:
        name = match.group(1) or match.group(2)
        return env.get(name, "")

    out: List[str] = []
    index = 0
    while index < len(text):
        char = text[index]
        if char == "\\" and index + 1 < len(text) and text[index + 1] == "$":
            out.append("$")
            index += 2
            continue
        if char == "$":
            if text.startswith("${", index):
                end = text.find("}", index)
                if end != -1:
                    out.append(env.get(text[index + 2:end], ""))
                    index = end + 1
                    continue
            match = re.match(r"\$([A-Za-z_][A-Za-z0-9_]*)", text[index:])
            if match:
                out.append(env.get(match.group(1), ""))
                index += match.end()
                continue
        out.append(char)
        index += 1
    return "".join(out)


def tokenize(text: str) -> List[str]:
    try:
        return shlex.split(text, posix=True)
    except ValueError:
        return text.split()


class BuildfileParser:
    """Parse one buildfile (and anything it includes) into an :class:`Image`."""

    def __init__(self, env: Optional[Dict[str, str]] = None, follow_includes: bool = True) -> None:
        self.env: Dict[str, str] = dict(os.environ)
        self.env.setdefault("QNX_TARGET", "/qnx800/target/qnx")
        if env:
            self.env.update(env)
        self.follow_includes = follow_includes

    # -- public ---------------------------------------------------------------
    def parse(self, path: str) -> Image:
        if not os.path.isfile(path):
            raise BuildfileError("buildfile not found: %s" % path)
        image = Image(path=path)
        self._parse_file(path, image, depth=0)
        self._finalise(image)
        return image

    def parse_text(self, text: str, source: str = "<string>") -> Image:
        image = Image(path=source)
        self._parse_lines(text, source, image, depth=0)
        self._finalise(image)
        return image

    # -- internals ------------------------------------------------------------
    def _parse_file(self, path: str, image: Image, depth: int) -> None:
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as handle:
                text = handle.read()
        except OSError as error:
            raise BuildfileError("cannot read %s: %s" % (path, error))
        self._parse_lines(text, path, image, depth)

    def _parse_lines(self, text: str, source: str, image: Image, depth: int) -> None:
        lines = text.splitlines()
        state: Dict[str, object] = {"values": {}, "booleans": {}}
        index = 0
        while index < len(lines):
            line_no = index + 1
            line = lines[index]
            index += 1

            while line.endswith("\\") and not line.endswith("\\\\") and index < len(lines):
                line = line[:-1] + lines[index]
                index += 1

            raw = strip_comment(line)
            if not raw.strip():
                continue

            attrs_text, rest = split_attribute(raw)
            values: Dict[str, object] = {}
            booleans: Dict[str, bool] = {}
            if attrs_text is not None:
                values, booleans = self._attributes(attrs_text, image, source, line_no)
                # Image-level settings ([prefix=], [mount=], [+compress], ...)
                # apply to the whole image even when written on a file line.
                self._image_attrs(image, values, booleans)

            rest = rest.strip()
            inline_name = INLINE_OPEN.match(rest)

            # An attribute line with no file: sticky, and may be image-level.
            if not rest:
                self._sticky(state, values, booleans)
                self._image_attrs(image, values, booleans)
                continue

            if inline_name:
                name = expand_variables(inline_name.group("name").strip(), self.env)
                content_lines: List[str] = []
                closed = False
                while index < len(lines):
                    candidate = lines[index]
                    index += 1
                    if candidate.strip() == "}":
                        closed = True
                        break
                    content_lines.append(candidate)
                if not closed:
                    image.diagnostics.append(Diagnostic(
                        source, line_no, "inline file %r is not closed with '}'" % name))
                content = "\n".join(content_lines)
                entry = self._make_entry(
                    name, "inline", state, values, booleans, source, line_no,
                    content=content)
                image.entries.append(entry)
                if entry.is_bootfile:
                    self._parse_bootfile(entry, content, source, line_no + 1, image)
                if entry.is_script:
                    self._add_script(entry, content, source, line_no + 1, image)
                continue

            # file_specification: "target=host" or "host"
            spec_tokens = tokenize(expand_variables(rest, self.env))
            if not spec_tokens:
                continue
            spec = spec_tokens[0]
            if "=" in spec:
                target, host = spec.split("=", 1)
                if not target:
                    image.diagnostics.append(Diagnostic(
                        source, line_no, "missing target path in %r" % spec))
                    continue
                entry = self._make_entry(
                    target, self._kind_for(values, booleans), state, values,
                    booleans, source, line_no, host=host)
            else:
                entry = self._make_entry(
                    os.path.basename(spec.rstrip("/")), self._kind_for(values, booleans),
                    state, values, booleans, source, line_no, host=spec)

            if entry.is_script:
                content = self._read_host(entry.host, source, line_no, image)
                if content is not None:
                    script_source = self._host_path(entry.host, source) or source
                    self._add_script(entry, content, script_source, 1, image)
            if entry.is_bootfile and entry.content is None:
                content = self._read_host(entry.host, source, line_no, image)
                if content is not None:
                    entry.content = content
                    self._parse_bootfile(entry, content, source, line_no, image)

            if entry.booleans.get("include") and self.follow_includes and depth < 8:
                target_path = entry.host or ""
                self._parse_file_included(target_path, entry, image, depth)
                continue

            image.entries.append(entry)

    def _parse_file_included(self, path: str, entry: Entry, image: Image, depth: int) -> None:
        if not path:
            image.diagnostics.append(Diagnostic(entry.source, entry.line,
                                                "[+include] without a host file"))
            return
        if not os.path.isabs(path):
            path = os.path.join(os.path.dirname(entry.source) or ".", path)
        if not os.path.isfile(path):
            image.diagnostics.append(Diagnostic(
                entry.source, entry.line, "included buildfile not found: %s" % path))
            return
        self._parse_file(path, image, depth + 1)

    def _read_host(self, host: Optional[str], source: str, line: int,
                   image: Image) -> Optional[str]:
        resolved = self._host_path(host, source)
        if resolved is None:
            return None
        try:
            with open(resolved, "r", encoding="utf-8", errors="replace") as handle:
                return handle.read()
        except OSError:
            image.diagnostics.append(Diagnostic(
                source, line, "cannot read script/buildfile %r (host file)" % host))
            return None

    @staticmethod
    def _host_path(host: Optional[str], source: str) -> Optional[str]:
        if not host:
            return None
        if os.path.isabs(host):
            return host
        return os.path.join(os.path.dirname(source) or ".", host)

    def _attributes(self, text: str, image: Image, source: str, line: int
                    ) -> Tuple[Dict[str, object], Dict[str, bool]]:
        values: Dict[str, object] = {}
        booleans: Dict[str, bool] = {}
        for token in tokenize(text):
            conditional = token.startswith("?")
            if conditional:
                token = token[1:]
            if not token:
                continue
            if token[0] in "+-":
                key = token[1:]
                setting = token[0] == "+"
                if conditional and key in image.attrs:
                    continue
                booleans[key] = setting
            elif "=" in token:
                key, value = token.split("=", 1)
                key = key.strip()
                if conditional and key in image.attrs:
                    continue
                values[key] = value
            else:
                image.diagnostics.append(Diagnostic(
                    source, line, "attribute without +/-, - or '=': %r" % token))
        return values, booleans

    @staticmethod
    def _sticky(state: Dict[str, object], values: Dict[str, object],
                booleans: Dict[str, bool]) -> None:
        # [include], [virtual], [physical] and [module] describe the line they
        # are on, not every file that follows.
        state["values"].update(  # type: ignore[union-attr]
            {key: value for key, value in values.items()
             if key not in ("virtual", "physical", "module")})
        state["booleans"].update(  # type: ignore[union-attr]
            {key: value for key, value in booleans.items() if key != "include"})

    @staticmethod
    def _image_attrs(image: Image, values: Dict[str, object],
                     booleans: Dict[str, bool]) -> None:
        for key, value in values.items():
            if key in ATTRIBUTE_KEYS:
                image.attrs[key] = value
        for key, value in booleans.items():
            if key in ("compress", "bigendian", "big_pages", "dupignore", "autoso"):
                image.attrs[key] = value

    @staticmethod
    def _kind_for(values: Dict[str, object], booleans: Dict[str, bool]) -> str:
        kind = str(values.get("type", "file")).lower()
        if kind not in ("file", "link", "dir", "fifo"):
            return "file"
        return kind

    def _make_entry(self, target: str, kind: str, state: Dict[str, object],
                    values: Dict[str, object], booleans: Dict[str, bool],
                    source: str, line: int, host: Optional[str] = None,
                    content: Optional[str] = None) -> Entry:
        merged_values = dict(state["values"])  # type: ignore[arg-type]
        merged_values.update(values)
        merged_booleans = dict(state["booleans"])  # type: ignore[arg-type]
        merged_booleans.update(booleans)

        raw_target = target
        resolved = expand_variables(target, self.env)
        entry = Entry(
            target=resolved,
            raw_target=raw_target,
            kind=kind,
            attrs=merged_values,
            booleans=merged_booleans,
            host=host,
            content=content,
            line=line,
            source=source,
        )
        if kind == "link" and host is not None:
            entry.link_target = host
        entry.is_script = bool(merged_booleans.get("script"))
        entry.is_bootfile = "virtual" in merged_values or "physical" in merged_values
        return entry

    # -- script files ---------------------------------------------------------
    def _add_script(self, entry: Entry, content: str, source: str, first_line: int,
                    image: Image) -> None:
        commands = parse_script(content, source, first_line,
                                entry.target.rsplit("/", 1)[-1])
        image.scripts.append(ScriptFile(name=entry.target, entry=entry, commands=commands))

    # -- bootstrap file -------------------------------------------------------
    def _parse_bootfile(self, entry: Entry, content: str, source: str, first_line: int,
                        image: Image) -> None:
        boot = Bootfile(entry=entry)
        for offset, line in enumerate(content.splitlines()):
            raw = strip_comment(line)
            if not raw.strip():
                continue
            _, rest = split_attribute(raw)
            rest = rest.strip()
            if not rest:
                continue
            tokens = tokenize(expand_variables(rest, self.env))
            if not tokens:
                continue
            if ENV_ASSIGN.match(tokens[0]):
                name, value = tokens[0].split("=", 1)
                boot.env[name] = value
                continue
            boot.commands.append(tokens)
            name = tokens[0].rsplit("/", 1)[-1]
            if boot.startup is None and name.startswith("startup"):
                boot.startup = tokens
            if boot.kernel is None and name.startswith("procnto"):
                boot.kernel = tokens
        image.bootfiles.append(boot)

    # -- finalisation ---------------------------------------------------------
    def _finalise(self, image: Image) -> None:
        bootable = bool(image.bootfiles) or "virtual" in image.attrs or "physical" in image.attrs
        prefix = image.attrs.get("prefix")
        if prefix is None:
            prefix = qnx.DEFAULT_PREFIX if bootable else ""
        prefix = str(prefix or "").strip().strip("/")
        image.prefix = prefix
        mount = str(image.attrs.get("mount", qnx.DEFAULT_MOUNT) or qnx.DEFAULT_MOUNT)
        image.mount = mount if mount.startswith("/") else "/" + mount

        # mkifs prepends the mountpoint and the prefix to relative target names.
        base_parts: List[str] = []
        if image.mount.strip("/"):
            base_parts.append(image.mount.strip("/"))
        if prefix:
            base_parts.append(prefix)
        base = "/".join(base_parts)

        for entry in image.entries:
            if entry.target.startswith("/"):
                entry.target = "/" + "/".join(part for part in entry.target.split("/") if part)
            else:
                combined = (base + "/" + entry.target) if base else entry.target
                entry.target = "/" + "/".join(part for part in combined.split("/") if part)


def parse_script(content: str, source: str, first_line: int, name: str = "") -> List[Command]:
    """Parse a mkifs script file into commands.

    Only the documented subset is interpreted: modifier lists, internal
    commands, environment assignments, background ``&`` and plain command
    lines.  Anything else is kept verbatim on the command so reporters can show
    it.
    """
    commands: List[Command] = []
    sticky = Modifier()
    for offset, line in enumerate(content.splitlines()):
        line_no = first_line + offset
        raw = strip_comment(line)
        if not raw.strip():
            continue
        attrs_text, rest = split_attribute(raw)
        modifiers = Modifier()
        if attrs_text is not None:
            modifiers = parse_modifiers(attrs_text)
        rest = rest.strip()
        if not rest:
            sticky = sticky.merged_with(modifiers)
            continue
        effective = sticky.merged_with(modifiers)

        if ENV_ASSIGN.match(rest) and " " not in rest.strip():
            name_part = rest.split("=", 1)[0]
            commands.append(Command(
                index=len(commands), raw=raw.rstrip(), source=source, line=line_no,
                argv=[], modifiers=effective, env_assignment=rest.strip(),
                script_name=name))
            continue

        tokens = tokenize(rest)
        background = False
        if tokens and tokens[-1] == "&":
            background = True
            tokens = tokens[:-1]
        if not tokens:
            continue
        internal = None
        base = tokens[0].rsplit("/", 1)[-1]
        if base in qnx.INTERNAL_COMMANDS:
            internal = base
        if internal == "waitfor" and effective.external:
            internal = None
        commands.append(Command(
            index=len(commands), raw=raw.rstrip(), source=source, line=line_no,
            argv=tokens, modifiers=effective, background=background,
            internal=internal, script_name=name))
    return commands


def parse_modifiers(text: str) -> Modifier:
    """Parse the modifier list of a script line (``pri=``, ``cpu=``, ...)."""
    modifier = Modifier()
    for token in tokenize(text):
        token = token.strip()
        if not token:
            continue
        if token[0] in "+-":
            key = token[1:].lower()
            setting = token[0] == "+"
            if key in ("session", "critical", "external"):
                setattr(modifier, key, setting)
            continue
        if "=" not in token:
            continue
        key, value = token.split("=", 1)
        key = key.strip().lower()
        if key == "pri":
            match = re.match(r"^(\d+)\s*([fFrRoO]?)$", value.strip())
            if match:
                modifier.pri = int(match.group(1))
                letter = match.group(2).lower()
                modifier.policy = letter or None
        elif key == "cpu":
            value = value.strip()
            if value == "*":
                modifier.cpu = "*"
            else:
                try:
                    modifier.cpu = int(value)
                except ValueError:
                    modifier.cpu = value
        elif key == "argv0":
            modifier.argv0 = value.strip()
    return modifier


def load(path: str, env: Optional[Dict[str, str]] = None) -> Image:
    """Parse a buildfile, or the only buildfile inside a directory."""
    if os.path.isdir(path):
        candidates = sorted(
            name for name in os.listdir(path)
            if name.endswith((".build", ".bld")))
        if not candidates:
            raise BuildfileError("no *.build file in %s" % path)
        if len(candidates) > 1:
            raise BuildfileError(
                "%s contains several buildfiles (%s); name one"
                % (path, ", ".join(candidates)))
        path = os.path.join(path, candidates[0])
    return BuildfileParser(env=env).parse(path)


def iter_buildfiles(root: str) -> Iterable[str]:
    for base, _dirs, files in os.walk(root):
        for name in sorted(files):
            if name.endswith((".build", ".bld")):
                yield os.path.join(base, name)
