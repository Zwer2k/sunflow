Writing to the heat pump:

- An unavailable entity counts as a failed write, and a value the heat pump already has is not written again.
- A value that arrived although no answer came is no longer reported as changed by somebody else.
- With the heat pump's own heating curve, its room setpoint and Max T-Vorlauf are written again when they never arrived.
  Where that curve cannot give the flow target (mild weather), Sunflow no longer writes the same slope until the day's
  budget is gone.
- A lowered upper limit of the set value holds at once, however small the step.
- "Write now" says so when the value did not go through.
