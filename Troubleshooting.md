# Troubleshooting

## Garbled Printout on Linux

On my Linux system (kernel 6.4.0, bluez 5.71) with a Realtek Bluetooth dongle
(USB ID 0bda:8771) the printouts were fine for about 25 mm and then got garbled,
with lines swapping places.

It seems that the reason was that the computer was sending the data too slow for
the printer (30-50 ms connection interval) and the printer's buffer ran dry. I
fixed it by using a 7.5-15 ms connection interval.

Unfortunately, applying the fix is rather convoluted. You need to do this as root:

1. Change `/etc/bluetooth/main.conf`, in the `[LE]` section:
    ```ini
    MinConnectionInterval=6
    MaxConnectionInterval=12
    ```
    (the numbers get multiplied by 1.5 ms to get the actual timing)
2. `systemctl restart bluetooth`
3. Unplug and replug the USB Bluetooth adapter

This changes the timings for all devices that the computer communicates with,
which could result in decreased battery life.

Overall I consider this a workaround and am looking for a better solution.
