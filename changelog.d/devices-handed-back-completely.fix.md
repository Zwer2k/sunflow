Handing devices back is complete now, whichever way it happens. The integration's watchdog, which acts when the App
stops answering, also restores a charger's phases, its previous current or evcc mode and a battery's operating mode, and
knows a device from the first minute it is controlled. Own loads (heating rod, socket) are switched off when their
control ends, the App stops or there is no current plan; before, they stayed on. On shutdown all devices are handed back
at once, and the App gets 40 seconds for it instead of being killed after 10, so an unreachable device or an open browser
window no longer keeps the others from it. A device test can always restore the battery, also when the day's writes to
its flash memory are used up.
