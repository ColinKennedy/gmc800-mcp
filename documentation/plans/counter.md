# Read and control a GMC-800 over MCP

A user should be able to ask for a live reading, sample a short interval,
inspect settings, or deliberately send one button press or synchronize the
clock. The client should never have to construct serial frames.

Use a separate serial connection per call so another application can use the
port between requests. Check the identity first. A silent read can be retried
once. A repeated menu press could confirm an unintended change.

Check all eight tools with an in-memory MCP client and simulated USB. Verify
structured read results separately on Re2.01 with smoke.py. Before adding a
direct setting change, establish the exact command, confirm it on the device
and verify that the original setting can be restored.

## Display mode

Use one show_page tool for all five pages. Test all 25 starting and target
combinations, including an already selected page. Cover positive and negative
offsets, wraparound, whole cycles, and conflicting arguments. Verify offsets
and absolute indices with a separate device read after each call. Read the counter before
sending a key, including after a person changes screens. Check each transition
and abort on unexpected feedback. Never send menu confirmation or change
units to identify a page.
