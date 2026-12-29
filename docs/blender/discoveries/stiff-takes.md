# Find why a take looks stiff

29 December 2026. Blender 5.3 on a laptop. Three fitted characters (slim, athletic and heavy), eight movements. One
viewer judged the films with the versions unlabelled and in random order.

Forty of 48 takes passed every contact check and the other eight only stretched the skin when seated. The viewer still
marked five of them stiff. None of the checks asked the questions below.

## Compare the limb with the recording

Measure how far each joint moves, first in the recording and then on the character. A joint that moves in one and not in
the other is the place to look.

| Found on the character | Cause | What was done |
|---|---|---|
| Both elbows stayed at 14.5 degrees for a whole walk. The recording moves them through 16 to 23 | The performer's arms hang almost straight, at 5 to 9 degrees. The arm was limited to 99.2% of its length so that it never locks, and every frame hit the limit | Lay the recorded bend on top of 17 degrees. The elbows then moved 16 to 20 |
| One knee never got straighter than 36 degrees, the other reached 15 | The fitted bones of one leg were 29 mm longer. On a level floor that knee has to stay bent | Scale the longer leg's bones to the shorter's length, 3 to 6%. The difference fell to 2 degrees or less |
| A hand went 74 mm out and back on every stride | It was pushed clear of a loose shirt each time it passed, and let back in | Hold one push, the median, for the whole walk. The hand brushes the shirt by 3 mm |
| A calm walk hardly swung its arms | The swing had been cut to three quarters to make it calm | Keep the recorded swing and only slow it down |

Check the legs before keying anything. A model that stands with one foot further out gives longer bones on that side:

```python
for name in ("thigh.", "shin."):
    left, right = (rig.data.bones[name + side].length for side in "LR")
    print(name, round(1000 * (left - right)), "mm")
```

Take each knee and each elbow on its own. A check that pooled both knees passed the walk that limped.

A larger push for the hand also cured the dodging, but both arms then stood out like a gunslinger's. Look at the frames
after a number improves.

## Breathe before a reach

A breath moves the chest and the chest carries the arm. Added after a hand had been placed on a table, it pushed the
fingers 32.5 mm into the top. Added before, so that the reach is found from the breathing body, it was 27.9 mm
against a limit of 30. Key every slow movement of the body before the verb that has to touch something.

## Make calm and lively different acts

The first dial changed speed and size. A lively take measured 1.3 to 2.2 times as much movement as its calm twin, and the
viewer told 4 of 24 pairs apart.

| What differed | Movement, lively over calm | Told apart |
|---|---:|---:|
| Speed and size, eight movements | 1.3 to 2.2 | 4 of 24 |
| Posture and more speed: sitting, standing up, picking up, putting down | 1.4 to 1.6 | 0 of 12 |
| The same four, and a glance to each side when the act is done | 1.5 to 1.7 | 12 of 12 |
| Talking, with the hands higher and wider and the weight going from foot to foot | 1.9 | 3 of 3 |

Speed also went up in the third row, from 1.35 against 0.8 to 1.55 against 0.7, so the glance is not shown to be the only
cause.

**Calm is slower and lower, not stiller.** A calm talker whose hips and head moved 6 mm a second was marked stiff on all
three characters. With the hips at about 20, a slow turn of the head and fuller hand movements, none was.

## Limits

- One viewer. Two walks marked stiff on one page passed an hour later on another, so show a doubtful take twice.
- The viewer could not tell the last walk repairs from the takes before them. The measurements improved. Whether anybody
  sees it is not shown.
- Hips that moved with a reach could not be told from hips that stood still.
- All the lively characters end with the same two glances. Vary them before two share a scene.
- The heavy character's arms still hang wide in a walk.

The walks used [100STYLE](https://zenodo.org/records/8127870) by Ian Mason, CC BY 4.0. See
[a recorded walk](recorded-walk.md) for the method and [how a clip stands](clip-stance.md) for the stance.
