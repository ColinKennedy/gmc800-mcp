# GMC-800 MCP

Local stdio server for GQ GMC-800 Re2.01. Run `uv sync --locked` and `uv run server.py`.
For a client, use the absolute path to .venv/Scripts/python.exe as command and the
absolute path to server.py as its only argument. Set GMC800_PORT in the server
environment to override COM3. Each call reads that value, opens 115200 8N1,
checks GETVER, and releases the port afterward. Close other serial clients first.
A firmware mismatch stops the operation before any settings command.

## Tools

- get_device_info returns port, firmware and the counter's local date and time.
- get_display_mode reads the selected tab from GETCFG byte 26 on each call.
  The inferred names for codes 0 through 4 are dose_rate, graphic, dosimeter,
  history and menu. Other codes return unknown. This cannot identify a popup,
  submenu, or the actual pixels on the screen.
- `show_page` accepts exactly one argument. Choose a name such as
  `show_page(page="dosimeter")`, an absolute zero-based index such as
  `show_page(index=2)`, or a signed integer offset such as `show_page(2)`
  for two forward and `show_page(-2)` for two back. MCP clients send
  `{"page": -2}` for the latter. The absolute index range is 0 through 4
  in the order above. Offsets wrap around five pages. Zero and multiples
  of five send no key. The counter cycles forward, so moving two back
  takes three presses. Each press requires acknowledgement and mode readback.
  If navigation stops, check the display before retrying a relative move.
  Do not use while editing settings. Back can leave a menu or remove a digit.
- get_live_reading returns host time and successive CPM and CPS readings.
- sample_radiation(samples=10) takes 2 to 30 samples about a second apart.
  The summary describes overlapping CPM readings. It cannot count individual pulses.
- get_settings returns selected fields inferred from PyGMC 0.16 DeviceSpec404.
  Save mode 0/1/2/3 means off/second/minute/hour. Power saving 0/1/2 means
  dim/screen off/disabled. Theme 0 means dark. LED, vibration and click are
  0 off or 1 on. Volume ranges from 0 to 15 and backlight from 0 to 30.
  Confirm alarm settings on the device. The firmware layout is unofficial.
- sync_clock writes local computer time once and checks the clock. Future
  log timestamps can change. Check the device if the acknowledgement fails.
- press_button(button) sends one back, down, up or menu key. Watch the screen
  before and after each call. Menu can confirm destructive operations. Use get_display_mode for an inferred tab. Use the physical controls if the display does not respond.

## Checks and limitations

Run `uv run mypy --strict .` to check all Python files, `uv run ruff check .` for linting, and `uv run pytest` for simulated hardware and `uv run smoke.py` for the five
read tools through MCP with the counter attached. Display cycling was tested
on Re2.01. The other keys and clock writes were tested in simulation. No raw commands or flash writes are exposed.

On Re2.01 consecutive commands needed spacing. GETCFG took about one second
for 512 bytes. GETVOLT was silent. SETVOICEVOLUME with a binary 14 produced
no acknowledgement or configuration change. Sending 15 again left the full
block identical. Verify the command format and audible behavior before adding
a setter. See [GQ support](https://www.gqelectronicsllc.com/forum/topic.asp?TOPIC_ID=10394)
and the [manual](https://www.gqelectronicsllc.com/GMC-800UserGuide.pdf#page=28).
