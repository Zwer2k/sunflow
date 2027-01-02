"""Fixed values of the flow temperature control (design/heat_pump.md and heat_pump_device.md)."""

# Deadband of writing (12): a new set value is written only when it differs by more than this from the
# written one. A profile may override it in flow_control.writes.deadband.
DEADBAND_K = 0.5
# The user's deadband per heat pump (DeviceConfig.flow_deadband_k, 12): at most this; it never lowers the
# deadband below the measured swing. The settings offer these values and show per value what it would have
# caused over the last DEADBAND_PREVIEW_DAYS days.
DEADBAND_USER_MAX_K = 5.0
DEADBAND_CHOICES_K = (0.5, 0.75, 1.0, 1.25, 1.5, 2.0, 2.5, 3.0)
DEADBAND_PREVIEW_DAYS = 14
# Minimum spacing of two writes of the set value (12), fallbacks when the profile leaves them out
# (flow_control.writes.min_interval, protect_interval): normal writes and protection steps. A profile
# value below WRITE_INTERVAL_FLOOR_S counts as that: the heat pump takes a new value over only after
# 30-60 s, a shorter spacing would write before the effect of the last value shows.
WRITE_MIN_INTERVAL_S = 5 * 60
WRITE_PROTECT_INTERVAL_S = 2 * 60
WRITE_INTERVAL_FLOOR_S = 60
# Write budget of the set value (12, EepromGuard), fallbacks when the profile leaves them out
# (flow_control.writes.per_day, emergency_per_day, per_hour): normal writes per day, an emergency
# quota on top only for protection steps, and at most this many writes in any 60 minutes.
WRITE_PER_DAY = 48
WRITE_EMERGENCY_PER_DAY = 24
WRITE_PER_HOUR = 6
# Writes kept for counting: a local day (up to 25 h at a change of daylight saving time) and the last hour
WRITE_TIMES_KEEP_S = 26 * 3600
# Coarsest step of the written set value (heat_pump_device.md 1.6): with a coarser one the rounding alone exceeds the
# deadband (e.g. step 1.0 of a firmware without tenths). Firmware property, so not the profile's deadband.
MAX_SETPOINT_STEP_K = DEADBAND_K
# The heat pump limits the flow itself (section 4, e.g. T-Vorlauf Nacht in a setback time): the
# effective setpoint stays more than the deadband below the set value for longer than this. Longer
# than taking over a new set value (30-60 s), counted from Sunflow's own write.
SELF_LIMIT_AFTER_S = 5 * 60
# Fallbacks when a profile leaves them out (heat_pump_device.md 2)
SETTLE_AFTER_BYPASS_S = 10 * 60
FROZEN_AFTER_S = 10 * 60

# Room setpoint of the climate entity "Haus" (6): range, default and the resolution Sunflow stores, which is
# also the step of the entity. Not heating is mode off, not a low setpoint; values outside are refused.
ROOM_SETPOINT_MIN_C = 18.0
ROOM_SETPOINT_MAX_C = 27.0
ROOM_SETPOINT_DEFAULT_C = 21.0
ROOM_SETPOINT_RESOLUTION_C = 0.1
# Margin of the planning around the room setpoint (6, 14): preheat up to +PREHEAT, lower down to
# -LOWER; each in 0..ROOM_MARGIN_MAX_K, stored to ROOM_SETPOINT_RESOLUTION_C. A missing or broken value
# counts as its start value (no error on loading); the API refuses values outside.
ROOM_PREHEAT_DEFAULT_K = 1.0
ROOM_LOWER_DEFAULT_K = 0.0
ROOM_MARGIN_MAX_K = 3.0
ROOM_MARGIN_STEP_K = 0.1
# Planning with the house (14): € per K and hour the planned room temperature lies away
# from the setpoint within the margin, up or down alike - small against a real saving, so the plan stays
# on the setpoint without one. Not a setting.
PLAN_DEVIATION_EUR_PER_KH = 0.05
# Below the margin: far above what heating a kelvin costs (practically hard); above it: dear, but the
# sun may push the house there
PLAN_COLD_EUR_PER_KH = 50.0
PLAN_WARM_EUR_PER_KH = 0.2
# What the heat pump draws to hold the setpoint is taken out of the house load forecast (which learned
# it), at most this share of the forecast per slot
PLAN_MAX_LOAD_SHARE = 0.7
# The heat pump's last sample counts for the planning this long (room temperature, outside, program)
PLAN_SAMPLE_MAX_AGE_S = 10 * 60

# Room correction (9): the flow excess asked for besides the hold curve is Kp · (setpoint − room) plus a slow
# integral part. Both gains follow from the learned inertia of the house (hours the room needs per kelvin of
# flow excess, curve.py): the room is to approach its setpoint with the time constant inertia /
# CORRECTION_TAU_DIVISOR within CORRECTION_TAU_RANGE_H, which gives Kp (within CORRECTION_KP_RANGE) and the
# integral time (within CORRECTION_TI_RANGE_H). The integral part moves only outside CORRECTION_DEADBAND_K, stays
# within ±CORRECTION_LIMIT_K and counts at most CORRECTION_MAX_STEP_S after a gap.
CORRECTION_TAU_DIVISOR = 6.0
CORRECTION_TAU_RANGE_H = (6.0, 24.0)
CORRECTION_KP_RANGE = (1.0, 6.0)
CORRECTION_TI_RANGE_H = (3.0, 48.0)
CORRECTION_DEADBAND_K = 0.05
CORRECTION_LIMIT_K = 6.0
CORRECTION_MAX_STEP_S = 30 * 60
# Above the setpoint the whole range of the set value is used before the block (9, 11): from
# ROOM_DEADBAND_K above it the flow target falls in a straight line to the lowest set value at
# BLOCK_ROOM_ABOVE_K above it.
ROOM_DEADBAND_K = 0.2
# The room temperature for the control (9) is its mean over ROOM_MEAN_S. When the rooms it is made of change (one
# leaves for a fast change or comes back, 6), it does not jump: the step fades with the time constant ROOM_BLEND_S.
ROOM_MEAN_S = 15 * 60
ROOM_BLEND_S = 3600
# Outside temperature for the control (7): the measured value is averaged over OUTSIDE_MEAN_S; the expected
# change from the hourly forecast is added, at most ±OUTSIDE_AHEAD_LIMIT_K; the forecast is read again every
# OUTSIDE_FORECAST_EVERY_S and used for at most OUTSIDE_FORECAST_KEEP_S.
OUTSIDE_MEAN_S = 15 * 60
OUTSIDE_AHEAD_LIMIT_K = 5.0
OUTSIDE_FORECAST_EVERY_S = 30 * 60
OUTSIDE_FORECAST_KEEP_S = 6 * 3600

# Fast change (6, airing, cooking ...), per room; start values of the setting house.fast_change: an event
# starts when the room changed by at least FAST_START_K within FAST_START_MIN, down or up (the value before
# counts as long as the sensor showed it). In kelvin, not in steps of the sensor, so it works the same for
# sensors reporting in 0.1, 0.3 or 0.5 K. It ends once the fast part is over - the room moved by at most
# FAST_SETTLE_K over the last FAST_SETTLE_MIN - at the latest after FAST_MAX_H; the slow rest counts again.
# Meanwhile the room does not count for the room temperature. Ended events are
# shown for VENT_RECENT_KEEP, at most VENT_RECENT_MAX of them.
FAST_START_K = 0.8
FAST_START_MIN = 20
FAST_SETTLE_K = 0.5
FAST_SETTLE_MIN = 30
FAST_MAX_H = 2.0
# Allowed ranges of the setting
FAST_START_K_RANGE = (0.2, 5.0)
FAST_START_MIN_RANGE = (5, 120)
FAST_SETTLE_K_RANGE = (0.1, 5.0)
FAST_SETTLE_MIN_RANGE = (10, 180)
FAST_MAX_H_RANGE = (0.5, 12.0)
VENT_RECENT_KEEP_S = 24 * 3600
VENT_RECENT_MAX = 20

# Type of the heating surfaces (setting house.heating_surface): start slope of the hold curve (8) when the heat
# pump does not tell its own, start limits of the set value (10), start value of the inertia of the house (8,
# hours per kelvin; slower surfaces react later) and how far the control looks ahead in the forecast (7, hours).
HEATING_SURFACE_DEFAULT = "underfloor"
HEATING_SURFACES: dict[str, dict[str, float]] = {
    "underfloor": {"slope": 0.6, "min_c": 25.0, "max_c": 40.0, "inertia_h": 100.0, "ahead_h": 3.0},
    "mixed": {"slope": 1.0, "min_c": 25.0, "max_c": 50.0, "inertia_h": 60.0, "ahead_h": 2.0},
    "radiator": {"slope": 1.4, "min_c": 30.0, "max_c": 55.0, "inertia_h": 30.0, "ahead_h": 1.0},
}


def _surface(surface: str | None) -> dict[str, float]:
    return HEATING_SURFACES.get(surface or "", HEATING_SURFACES[HEATING_SURFACE_DEFAULT])


def curve_slope(surface: str | None) -> float:
    """Start slope of the hold curve for a heating surface type; the default type for an unknown one."""
    return _surface(surface)["slope"]


def curve_inertia_h(surface: str | None) -> float:
    """Start value of the inertia of the house (h per K) for a heating surface type."""
    return _surface(surface)["inertia_h"]


def outside_ahead_h(surface: str | None) -> float:
    """How far the control looks ahead in the outside temperature forecast (h) for a heating surface type."""
    return _surface(surface)["ahead_h"]


# Hold curve (8), learned from heat_pump_samples every CURVE_REFRESH_S from the hours since learning began. Each
# hour gives an observation over the last CURVE_WINDOW_H hours (from CURVE_WINDOW_MIN_H on): mean of room −
# outside, mean flow excess over the room and the drift of the room. Observations are kept per range of room −
# outside (CURVE_RANGE_K wide, at most CURVE_RANGE_KEEP each); one counts half once CURVE_DISPLACE_H newer ones
# of its range came. The line is pulled to the start curve as if CURVE_PRIOR_HOURS hours on it said so, spread
# over CURVE_PRIOR_X_K of room − outside; what a range knows beyond the line is damped as if CURVE_SHRINK_H hours
# on the line said so. A point set by the user counts like CURVE_USER_POINT_H hours measured there. Slope within
# the range of the heat pump's own slope entity, else CURVE_SLOPE_RANGE; shift within ±CURVE_SHIFT_RANGE_K;
# inertia within CURVE_INERTIA_RANGE_H. The share of the time the heating circuit is served counts over the
# last CURVE_SHARE_HOURS, not below CURVE_SHARE_MIN. CURVE_SLOPE_LIMIT only bounds what config.json may hold.
CURVE_REFRESH_S = 3600
CURVE_WINDOW_H = 12
CURVE_WINDOW_MIN_H = 6
CURVE_RANGE_K = 3.0
CURVE_RANGE_KEEP = 300
CURVE_DISPLACE_H = 72.0
CURVE_PRIOR_HOURS = 24
CURVE_PRIOR_X_K = (5.0, 15.0, 25.0)
CURVE_SHRINK_H = 12.0
CURVE_USER_POINT_H = 24.0
CURVE_INERTIA_RANGE_H = (10.0, 500.0)
CURVE_SHARE_HOURS = 24
CURVE_SHARE_MIN = 0.5
CURVE_SLOPE_RANGE = (0.0, 3.0)
CURVE_SLOPE_LIMIT = 10.0
CURVE_SLOPE_STEP = 0.01
CURVE_SHIFT_RANGE_K = 10.0
# Rows of heat_pump_samples are read in pieces of this many days when the hold curve is learned from the start
CURVE_READ_DAYS = 14
# The flow excess a point of the user may name (flow over the room setpoint, K)
CURVE_POINT_RANGE_K = (-5.0, 45.0)

# Limits (10). The set value stays within the start limits of the heating surface type (HEATING_SURFACES)
# and the entity's own range (its min/max). Without a step of the entity the coarsest allowed one
# counts (rounding then still goes the safe way).
# Range a user setting of the set value limits (DeviceConfig.flow_min_c/flow_max_c) may name at all; within
# it the entity's range still narrows the setting
FLOW_LIMIT_LOW_C = 15.0
FLOW_LIMIT_HIGH_C = 70.0
DEFAULT_SETPOINT_STEP_K = MAX_SETPOINT_STEP_K
# Heat output of the heat pump, learned from steady running in heat_pump_samples. The lowest: a low quantile of
# the heat of the last POWER_LEARN_DAYS (at least POWER_MIN_ROWS rows; the profile's start value until learned).
# The highest delivered so far, per range of the outside temperature POWER_RANGE_K wide: a high quantile of the
# newest POWER_RANGE_ROWS rows of the range, from at least POWER_RANGE_MIN_ROWS; newer rows displace only older
# ones of their range, time alone none (as the hold curve, 8). What the heat pump delivered, not what it could:
# no start value
POWER_MIN_KW_DEFAULT = 0.6
POWER_LEARN_DAYS = 28
POWER_MIN_ROWS = 288
POWER_MIN_QUANTILE = 0.05
POWER_MAX_QUANTILE = 0.99
POWER_RANGE_K = 3.0
POWER_RANGE_ROWS = 288
POWER_RANGE_MIN_ROWS = 72
# Heat counted for the output range (W)
POWER_HEAT_MIN_W = 200.0
POWER_HEAT_MAX_W = 30_000.0

# Protection layer (11). It holds no temperature of the plant: every distance is measured at the plant itself
# (learned.py) and every caution is a multiple of the plant's own swing. What is fixed here are times that only
# save writes, counts ("several times") and ratios without a unit - the same for every heat pump.
# Fallback when the profile leaves out heating_block.min_duration.
BLOCK_MIN_S = 20 * 60
# Restart: the compressor off although heat is wanted (also after hot water or defrost) for longer than the heat
# pump takes for its own restarts (learned: RESTART_WAIT_FACTOR times the RESTART_OWN_QUANTILE of the pauses the
# heat pump ended itself, from RESTART_OWN_MIN of them on), at most and until then RESTART_AFTER_S; at once when
# Sunflow lowered the set value within STOP_AFTER_WRITE_S before the stop. Then Sunflow raises the set value to
# the colder of flow and return (with the compressor off the flow sensor may show heat left in the indoor unit,
# the return shows the heating circuit) + start margin (learned; unknown: RESTART_UNKNOWN_SWINGS swings), once;
# still off RESTART_AFTER_S later, the value is taken anew with RESTART_UNKNOWN_SWINGS swings more each time.
# Heat is wanted while the room is below its target + RESTART_DEMAND_K.
RESTART_AFTER_S = 5 * 60
RESTART_WAIT_FACTOR = 2.0
RESTART_OWN_QUANTILE = 0.95
RESTART_OWN_MIN = 3
RESTART_UNKNOWN_SWINGS = 2.0
RESTART_DEMAND_K = 0.5
# Steady running begins this long after a start: before, the set value is only tracked, not lowered
LOWER_AFTER_S = 10 * 60
# The distance to the setpoint counts the peak of Tv over the last PEAK_LOOKBACK_S of running: longer than a slow
# swing of the flow, else the set value follows it up and down
PEAK_LOOKBACK_S = 20 * 60
# Whether anything is left to lower goes by a shorter peak: the flow just fell, the set value follows it soon
PEAK_RECENT_S = 5 * 60
# Wanted off (block): the room is BLOCK_ROOM_ABOVE_K above its target although the flow target is at the lowest set
# value and nothing is left to lower; released when back within ROOM_DEADBAND_K
BLOCK_ROOM_ABOVE_K = 0.5
# Swing learned from heat_pump_samples: rows of steady running (the row and SWING_STEADY_ROWS before with the
# compressor on in at least STEADY_COMPRESSOR_SHARE of their minutes, no start), at least SWING_MIN_ROWS, their
# SWING_QUANTILE of tv_max − tv.
SWING_MIN_ROWS = 12
SWING_QUANTILE = 0.95
SWING_STEADY_ROWS = 3
STEADY_COMPRESSOR_SHARE = 0.99
# Distances to the setpoint (11), learned from the whole recording (GUARD_LEARN_DAYS: as far as it reaches) -
# knowledge does not age by the calendar, only a newer observation replaces it. Ran through: the
# SEVERAL_TIMES-th largest distance of the peak of Tv above the effective setpoint in rows of steady running
# without events. Stopped: every compressor stop is classified by what follows within STOP_CLASSIFY_S (defrost,
# hot water), the block (also Sunflow's own within STOP_AFTER_WRITE_S before), the heat pump following a
# setpoint of its own - else it is the shutdown rule when Tv was more than a swing above the set value in
# force. Such a stop counts at once when the set value was lowered within STOP_AFTER_WRITE_S before or its
# distance is beyond what the compressor ran through; the others count from SEVERAL_TIMES on (the
# SEVERAL_TIMES-th smallest). A stop is refuted once the compressor ran through its distance SEVERAL_TIMES
# afterwards. Probing allows PROBE_SWINGS swings beyond what the compressor ran through (the set value lands a
# swing short of that: a step larger than the deadband of writing, which is a swing). Start margin: the
# SEVERAL_TIMES-th smallest distance of the set value above the colder of flow and return at a start in heating
# after a pause. The status shows the latest STOPS_SHOWN stops.
GUARD_LEARN_DAYS = 365
SEVERAL_TIMES = 3
PROBE_SWINGS = 3.0
STOP_CLASSIFY_S = 10 * 60
STOP_AFTER_WRITE_S = 120
STOPS_SHOWN = 30
# Shown in the status: the latest planned writes
GUARD_RECENT_MAX = 20

# Foreign writers (12). A change of the set value by someone else starts an episode
# (journal once); it ends FOREIGN_EPISODE_S after the last such change. A change to the value Sunflow
# wrote itself counts as its own within OWN_WRITE_CONFIRM_S of that write (from part 4.7).
FOREIGN_EPISODE_S = 24 * 3600
OWN_WRITE_CONFIRM_S = 10 * 60
# A value beside the set value (room setpoint and upper limit of the heat pump's own curve) that never shows at the heat
# pump is written this often in a row (12)
WRITE_TRIES = 3
# A real write that did not go through is tried again after the minimum spacing, doubled with every further failure,
# at most this long (12)
RETRY_MAX_S = 60 * 60

# Writing for real (12): the heat pump takes a written set value over within ADOPT_DELAY_S
# (fallback when the profile leaves out flow_control.adopt_delay); after it Sunflow checks the real
# Max T-Vorlauf and the effective setpoint. The room thermostat block Sunflow switched is its own while the
# real state follows within OWN_WRITE_CONFIRM_S.
ADOPT_DELAY_S = 60
