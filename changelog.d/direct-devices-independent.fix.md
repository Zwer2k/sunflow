Devices connected directly (Modbus, HTTP) no longer depend on each other: one that does not answer holds up neither the values
of the others nor the heartbeat a wallbox needs every few seconds. Sunflow writes its values anew when the control of such a
device begins again, after the device was without power, and when a stopped wallbox goes on charging. The heartbeat always ends
when the device is given back, and after half an hour without Home Assistant directly connected devices go back to their own
control instead of going on with the last command.
