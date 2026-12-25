# USB access and tool boundaries

The server accepts a single configured port and checks GETVER on each call.
Only GMC-800Re2.01 is supported. A lock covers the whole call, including
multi-sample reads. The device dropped some immediately consecutive commands.
Spacing them by 120 ms worked in repeated reads. GETCFG returned 512 bytes
over about one second, so short or partial frames must never become settings.

CPM and CPS are consecutive four-byte big-endian reads. Each sample records
the host time after both queries. CPM windows overlap, so their mean describes
the displayed readings and cannot be used as a total count.

The MCP client sees five read tools and three controls. Clock synchronization
requires an acknowledgement and readback. A button press reports only what
was sent because the LCD cannot be read directly. See the README for
firmware experiments and unsupported settings.

## Inferring the selected display

GQ support lists IdleDisplayMode at offset 26 in GETCFG. On Re2.01 three
KEY0 frames each returned AA and changed only that byte, from 4 to 0 to 1
to 2. The mode names follow the order on page 13 of the user manual. These
are inferred labels. The LCD, overlays, and menu depth remain unobserved.
Check for the next code after each acknowledged press instead of assuming
that a command succeeded. Abort on an unknown code or an unexpected change.

One acknowledged press from 4 initially returned 4, then a later read gave 0.
The server polls the previous value up to three times without repeating the
press. A different unexpected value stops navigation immediately. In a live
MCP run from 0, two acknowledged presses reached 2 and a separate read
returned 2. The transitions from 2 to 3 and 3 to 4 have only simulated coverage.
