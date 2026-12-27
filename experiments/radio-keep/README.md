# Keeping single songs from the radio

First question: do the song times the stations announce fit what is heard?
One hour each of FIP, FIP Jazz and Radio Paradise, 2026-12-27, 18:01-19:03
(`record.py`, then `measure.py`):

| station | song changes | sound after the announcement | real change, measured from that |
|---|---|---|---|
| FIP | 17 | about 3-4 s | mostly within 1-2 s |
| FIP Jazz | 13 | about 2.5 s | mostly within 1-2 s |
| Radio Paradise | 14 | about 0 s | -6 to +3 s: songs run into each other |

- "After the announcement" is on the clock of the live edge of the stream, not
  counting the seconds the stations send in advance on connecting.
- FIP corrects a start by up to 12 s until the song is on, and the end once
  more: the times have to be read again after the song, not only at its start.
- The countdown of Radio Paradise gives the next change; it covers no lead-in.
- Extra seconds at both ends: 5 for FIP, 8 for Radio Paradise.
- Tried live the same evening with the real service: FIP cut 3 s before the song
  and 4 s after it; Radio Paradise complete, with up to 14 s of the song before.
- Heard changes are found by level and spectrum, not by ear.
