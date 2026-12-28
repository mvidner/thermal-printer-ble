# Protocol

This describes how a host talks to the Tronic Mini Pocket Printer
("Thermo Printer") over Bluetooth LE. It was reverse-engineered, so the
[frame reference](#frame-reference) marks how each detail is known.

Sources:

- **capture**: [`protocol/thermo-printer.btsnoop.log`](../protocol/thermo-printer.btsnoop.log),
  the official Android app printing [`protocol/font_samples.png`](../protocol/font_samples.png).
  `tests/test_protocol.py` checks this library against it byte for byte.
- **printer**: this library printing on a real printer.
- **Pyrkosz**: [pyrkoszzz/tronic-pocket-printer](https://github.com/pyrkoszzz/tronic-pocket-printer),
  where nothing else confirms it.

Conventions: bytes are in hex. Multi-byte numbers are big-endian. `→` is host
to printer and `←` is printer to host. `..` means zero padding.

## Transport

|                       |                                                                |
|-----------------------|----------------------------------------------------------------|
| Advertised name       | `Thermo Printer`                                               |
| Write characteristic  | `0000ffe1-0000-1000-8000-00805f9b34fb`, write without response |
| Notify characteristic | `0000ffe2-0000-1000-8000-00805f9b34fb`                         |

All traffic is frames written to one characteristic and notifications from the
other. Control frames start with `5A`, followed by a command byte, and most are
zero-padded to 12 bytes. Image data packets start with `55` and are 100 bytes
long, so the ATT MTU must be at least 103.

## A session, step by step

This walks through the official app's session from the capture. Data packets
are abbreviated.

```mermaid
sequenceDiagram
    participant H as Host
    participant P as Printer
    H->>P: subscribe to ffe2 notifications
    P-->>H: 5A 02 status (every 2 s, throughout)
    H->>P: 5A 01 info request
    P-->>H: 5A 01 info reply (MAC)
    H->>P: 5A 0A challenge (nonce)
    P-->>H: 5A 0A reply (low CRC bytes)
    H->>P: 5A 0B answer (high CRC bytes)
    P-->>H: 5A 0B 01 accepted
    H->>P: 5A 0C density
    P-->>H: 5A 0C echo
    H->>P: 5A 04 start job (packet count)
    P-->>H: 5A 04 echo
    loop until all packets are printed
        H->>P: 55 data packets
        P-->>H: 5A 08 pause (buffer full)
        P-->>H: 5A 05 resume from index
    end
    P-->>H: 5A 06 job complete (packet count)
    H->>P: 5A 04 end job
    P-->>H: 5A 04 echo
```

### Device info

```
→ 5a 01 00 00 00 00 00 00 00 00 00 00   info request
← 5a 01 00 03 26 08 13 00 8c b3 01 00   info reply
```

Bytes 4–9 of the reply are the printer's MAC address, which is also its
Bluetooth address (`26:08:13:00:8C:B3`). Authentication needs it. According to
Pyrkosz, if byte 11 is `A4`, data packets carry 104 bytes of payload instead of
96. In the capture it is `00`. Bytes 2–3 and 10 are unknown.

### Authentication

```
→ 5a 0a 1f ab 78 15 25 fb a7 22 20 70   challenge
← 5a 0a 60 d2 3e 2e a3 45 b9 e7 04 93   reply
→ 5a 0b 4e 7d e4 bd e4 97 2f fd 9d 77   answer
← 5a 0b 01 00 00 00 00 00 00 00 00 00   accepted
```

The host picks ten random bytes, the nonce, and sends them in the challenge.
For each nonce byte, both sides compute CRC-16/XMODEM over that byte followed
by the six MAC bytes. For the first byte, `1F`, the input is
`1F 26 08 13 00 8C B3` and the CRC is `4E60`.

The printer replies with the ten low bytes (`60 …`), and the host answers with
the ten high bytes (`4E …`). The printer then sends `5A 0B 01` if the answer is
right.

CRC-16/XMODEM uses the polynomial `1021` with initial value 0, no reflection
and no final XOR. The CRC of the ASCII string `123456789` is `31C3`.

Anyone within radio range can see the MAC, so this shows only that the host
speaks the protocol. It does not prove that the host holds a secret. This
library checks the printer's reply, logs a warning on a mismatch, and goes on.

### Density

```
→ 5a 0c 06                              set density
← 5a 0c 06 00 00 00 00 00 00 00 00 00   echo
```

A 3-byte frame. Higher values print darker. The capture shows the app sending
`05` and then `06`. The range 0–6 comes from Pyrkosz.

### Print job

```
→ 5a 04 01 28 00 00 ff 00 00 00 00 00   start job: 0x128 = 296 packets
← 5a 04 01 28 00 00 ff 00 00 00 00 00   echo
→ 55 00 00 00 00 … 00 00                data packet 0
→ 55 00 01 00 00 … 00 00                data packet 1
  …
← 5a 06 01 28 01 00 00 00 00 00 00 00   job complete: 296 packets
→ 5a 04 01 28 01 00 00 00 00 00 00 00   end job
← 5a 04 01 28 01 00 00 00 00 00 00 00   echo
```

The start frame gives the number of data packets in the job. Byte 6 is the
largest number of black dots in any one row, capped at `FF`. The capture is
consistent with that, since its image has a solid 384-dot rule, but the meaning
comes from Pyrkosz. Byte 4 is `00` to start the job and `01` to end it.

Each data packet is `55`, a 16-bit packet index, 96 bytes of image data, and a
`00` byte. The [image data](#image-data) is one continuous stream cut into
packets, so it does not have to align with rows. The last packet is padded
with zeros.

The official app always sends an even number of packets, and so does this
library. The app also adds 16 blank rows at the top and pads the bottom to 592
rows. It is not known whether the printer needs any of this.

When the printer has printed every packet, it reports the count, and the host
closes the job with the end frame.

### Flow control

The printer prints at roughly 80 rows (40 packets) per second. It buffers about
100 packets, which is about 25 mm of paper, so the host usually fills the
buffer before printing catches up. The printer then sends **pause**. When it
has room again, it sends **resume** with the index of the packet it wants
next. The host continues from that index, even if it already sent that packet.

The capture shows that the official app does not stop when paused:

```mermaid
sequenceDiagram
    participant H as Official app
    participant P as Printer
    H->>P: packets 0 … 64
    P-->>H: 5A 08 pause
    H->>P: packets 65 … A7 (sent anyway)
    P-->>H: 5A 05 00 5F 01 resume from 5F
    H->>P: packets 5F … CF
    P-->>H: 5A 08 pause
    H->>P: packets D0 … 103
    P-->>H: 5A 05 00 C7 01 resume from C7
    H->>P: packets C7 … 127
    P-->>H: 5A 06 01 28 01 job complete
```

Each resume index is lower than the last packet the app had sent before the
pause arrived. So the printer drops the packets it has no room for, and the
host has to rewind. This library stops sending on pause and rewinds on resume.

The opposite problem is worse. If packets arrive more slowly than the printer
prints, the buffer runs dry, the printer never pauses, and the printout comes
out garbled. With the Linux default BLE connection interval and some adapters,
this happens after about 25 mm. See [troubleshooting.md](troubleshooting.md).
This library logs a warning when a job of 200 or more packets completes without
a single pause.

### Status

```
← 5a 02 5e 00 00 00 00 03 03 25 00 00   idle
← 5a 02 5c 00 00 00 00 06 03 25 23 23   printing
```

The printer sends a status about every 2 s, starting as soon as notifications
are on. Byte 2 is the battery charge in percent (`5E` = 94 %). Byte 3 is `01`
while the lid is open, with or without paper. With the lid closed it is `00`,
even without paper. According to Pyrkosz, a nonzero byte 5 means overheated.
Byte 7 was `03` while idle and `06` while printing. Bytes 8, 10 and 11 are unknown.
Byte 9 is the reading of the paper sensor. With the lid closed it was `1F`–`26`
with paper and `2A` without. With the lid open and the paper still it stayed at
`69`; moving the paper changed it up to `7C`. Byte 3 is probably this reading
compared to a threshold.

### Feed

```
→ 5a 03 n 00 00                         feed paper by n
```

The unit of `n` is 1 mm: two feeds by 80 moved the paper by 160 mm.
The printer echoes the frame.

After a job the printer feeds 10 mm by itself. A feed frame sent right after the
job replaces that: with `n` = 1 the paper moves less than without the frame.

Before a job the printer also feeds about 8.6 mm by itself. It does so for every
job, even within one connection. A feed frame sent before the job only adds to it.

## Frame reference

- capture: matches the official app capture.
- printer: works with this library on a real printer.
- Pyrkosz: from Pyrkosz only, not verified.

### Host to printer

| Frame                         | Length | Meaning                                | Known from                                |
|-------------------------------|--------|----------------------------------------|-------------------------------------------|
| `5A 01 ..`                    | 12     | info request                           | capture, printer                          |
| `5A 0A nonce[10]`             | 12     | auth challenge                         | capture, printer                          |
| `5A 0B high[10]`              | 12     | auth answer: high CRC bytes            | capture, printer                          |
| `5A 0C level`                 | 3      | density, 0–6                           | capture, printer; range: Pyrkosz          |
| `5A 04 count16 00 00 dots ..` | 12     | start job; `dots` = max black dots per row, capped at 255 | capture, printer; `dots` meaning: Pyrkosz |
| `5A 04 count16 01 00 ..`      | 12     | end job                                | capture, printer                          |
| `5A 03 n 00 00`               | 5      | feed paper by `n` mm                   | printer                                   |
| `55 index16 payload[96] 00`   | 100    | image data                             | capture, printer                          |
| `55 index16 payload[104] 00`  | 108    | image data on printers that ask for it | Pyrkosz                                   |

### Printer to host

All are 12 bytes in the capture.

| Frame                                     | Meaning                                      | Known from                        |
|-------------------------------------------|----------------------------------------------|-----------------------------------|
| `5A 01 ?? ?? mac[6] ?? flag`              | info reply; `flag` = `A4`: 104-byte payloads | capture, printer; `flag`: Pyrkosz |
| `5A 0A low[10]`                           | auth reply: low CRC bytes                    | capture, printer                  |
| `5A 0B ok ..`                             | auth result, `01` = accepted                 | capture, printer                  |
| `5A 02 battery paper ?? heat ?? state ..` | status, about every 2 s                      | battery: capture, printer; `paper`: printer (lid open); `heat`: Pyrkosz; `state`: capture |
| `5A 0C level ..`                          | density echo                                 | capture                           |
| `5A 03 n ..`                              | feed echo                                    | printer                           |
| `5A 04 …`                                 | start and end job echo                       | capture                           |
| `5A 08 ..`                                | pause sending                                | capture, printer                  |
| `5A 05 index16 01 ..`                     | resume sending from `index`                  | capture, printer                  |
| `5A 06 count16 01 ..`                     | job complete, `count` packets printed        | capture, printer                  |

## Image data

A row is 384 dots, 48 bytes, at 203 dpi. Within a byte, the most significant
bit is the leftmost dot, and 1 means black. Rows follow each other with no
padding. This is the same layout as the raster of a
[PBM P4](https://netpbm.sourceforge.net/doc/pbm.html) file 384 pixels wide,
so 96-byte packets carry exactly two rows each.

## Open questions

- What do the unknown bytes mean: bytes 2–3 and 10 of the info reply, status
  bytes 4, 6, 8, 10 and 11, and the trailing `01` of resume and job complete?
- What does the trailing `00` of a data packet mean? It is always `00` in the
  capture.
- Does the printer need the authentication? What does it do with a wrong
  answer?
- Does the start job's `dots` byte change anything, such as speed or heating?
- Does the printer need an even packet count?
- Which printers report `A4` and use 104-byte payloads?
