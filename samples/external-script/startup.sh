# Startup script for board.build, interpreted by the process manager at boot.
[pri=12] slogger2 &
[pri=14] devc-ser8250 -u1 0x3f8,4 &
[pri=20] demo-app -d /dev/ser1 &
