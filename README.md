# GMC-800 MCP

Local stdio server for GQ GMC-800 Re2.01. Run `uv sync --locked` and `uv run server.py`.
For a client, use the absolute path to .venv/Scripts/python.exe as command and the
absolute path to server.py as its only argument. Set GMC800_PORT in the server
environment to override COM3. Each call reads that value, opens 115200 8N1,
checks GETVER, and releases the port afterward. Close other serial clients first.
A firmware mismatch stops the operation before any settings command.

## Tools

- get_device_info returns port, firmware and the counter's local date and time.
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
  before and after each call. Menu can confirm destructive operations. No screen
  feedback is available. Use the physical controls if the display does not respond.

## Checks and limitations

Run `uv run mypy --strict .` to check all Python files, `uv run ruff check .` for linting, and `uv run pytest` for simulated hardware and `uv run smoke.py` for the four
read tools through MCP with the counter attached. Clock and key writes have
only been tested in simulation. No raw commands or flash writes are exposed.

On Re2.01 consecutive commands needed spacing. GETCFG took about one second
for 512 bytes. GETVOLT was silent. SETVOICEVOLUME with a binary 14 produced
no acknowledgement or configuration change. Sending 15 again left the full
block identical. Verify the command format and audible behavior before adding
a setter. See [GQ support](https://www.gqelectronicsllc.com/forum/topic.asp?TOPIC_ID=10394)
and the [manual](https://www.gqelectronicsllc.com/GMC-800UserGuide.pdf#page=28).
