# USB access and tool boundaries

The server accepts a single configured port and checks GETVER on each call.
Only GMC-800Re2.01 is supported. A lock covers the whole call, including
multi-sample reads. The device dropped some immediately consecutive commands.
Spacing them by 120 ms worked in repeated reads. GETCFG returned 512 bytes
over about one second, so short or partial frames must never become settings.

CPM and CPS are consecutive four-byte big-endian reads. Each sample records
the host time after both queries. CPM windows overlap, so their mean describes
the displayed readings and cannot be used as a total count.

The MCP client sees four read tools and two controls. Clock synchronization
requires an acknowledgement and readback. A button press reports only what
was sent because the screen is invisible to the protocol. See the README for
firmware experiments and unsupported settings.
