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

The server reads IdleDisplayMode at offset 26 in GETCFG. The five page names
follow the order on page 13 of the user manual. The page enumeration supplies
the MCP choices. USB cannot verify the LCD, overlays or menu depth.

Each show_page call starts from a fresh read. The page argument accepts a
name or a relative integer. The separate index argument always means an
absolute code from 0 to 4. From code 1, page=2 selects 3 and index=2 selects 2.
The device cycles forward, so the server reduces the offset modulo five.
A move of -2 takes three presses and a full cycle takes none. A relative
move uses the current code even if someone has changed pages by hand.
For example, a request for
dosimeter from dose_rate sends two short KEY0 presses through graphic.
An already selected page requires no press. Navigation wraps from menu
to dose_rate. Each key requires an AA acknowledgement. The mode can lag
behind that acknowledgement, so the server reads it up to three times
without repeating the press. Unknown codes and unexpected transitions
stop navigation immediately.
