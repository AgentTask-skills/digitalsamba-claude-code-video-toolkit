# Find why a take looks stiff

29 December 2026. Blender 5.3 on a laptop. Three fitted characters (slim, athletic and heavy), eight movements. One
viewer judged the films with the versions unlabelled and in random order.

Forty of 48 takes passed every contact check and the other eight only stretched the skin when seated. The viewer still
marked five of them stiff: three walks and two pick ups. The faults below were measured on those characters, and none
of the checks had asked about them. Repairing them improved the numbers. On later pages the viewer did not reliably tell
a repaired take from an unrepaired one, so none of them is shown to be what the viewer saw.

## Compare the limb with the recording

Measure how far each joint moves, first in the recording and then on the character. A joint that moves in one and not in
the other is the place to look.

| Found on the character | Why it measured that way | What was done |
|---|---|---|
| Both elbows stayed at 14.5 degrees for a whole walk. The recording moves them through 16 to 23 | The performer's arms hang almost straight, at 5 to 9 degrees. The arm was limited to 99.2% of its length so that it never locks, and every frame hit the limit | Lay the recorded bend on top of 17 degrees. The stiller elbow then moved 16 to 20 |
| One knee never got straighter than 36 degrees, the other reached 15 | The fitted bones of one leg were 29 mm longer, thigh and shin together. On a level floor that knee has to stay bent | Scale the longer leg's bones to the shorter's length, 3 to 6%. The difference between the knees fell from about 20 degrees to under 2 on the heavy character, and from 17 to 4 on the slim one |
| A hand went 74 mm out and back on every stride | It was pushed clear of a loose shirt each time it passed, and let back in | Hold one push, the median, for the whole walk. The hand brushes the shirt by 3 mm |
| A calm walk hardly swung its arms | The swing had been cut to three quarters to make it calm | Keep the recorded swing and only slow it down |

When scaling a leg, scale each bone along its length (`scale.y` on the pose bone) and set `inherit_scale` to `NONE` on
the shin and the foot. Otherwise the thigh's scale carries down. These repairs were made in private scripts and are not in
`lib/blender`.

Check the legs before keying anything. A model that stands with one foot further out gives longer bones on that side.
`rig` is the character's armature. Add the two numbers. A minus means the right leg is longer:

```python
for name in ("thigh.", "shin."):
    left, right = (rig.data.bones[name + side].length for side in "LR")
    print(name, round(1000 * (left - right)), "mm")
```

Take each knee and each elbow on its own. A check that pooled both knees passed the walk that limped.

A larger push for the hand also cured the dodging, but both arms then stood out like a gunslinger's. Look at the frames
after a number improves.

## Breathe before a reach

A breath moves the chest and the chest carries the arm. Key every slow movement of the body before the verb that has to
touch something, so that the reach is found from the breathing body.

On the worst take, a breath added after the hand was placed left the fingers 32.5 mm into the table top. Added before, it
was 27.9. That passes our limit of 30 and is still a deep overlap, so look at it as well. Two other lively pick ups
improved by 5 to 8 mm. None of the six takes of putting a thing down changed.

## Make calm and lively different acts

The first dial changed speed and size. The viewer was asked which of two takes was livelier and could answer that they
looked the same. Every pick made was right, so the misses below are pairs that looked the same.

| What differed | Movement, lively over calm | Told apart |
|---|---:|---:|
| Speed and size, eight movements | 1.3 to 2.2 | 4 of 24 |
| Posture and more speed: walking | 2.0 to 2.1 | 3 of 3 |
| The same: standing about | 3.0 to 3.1 | 3 of 3 |
| The same: looking at something | 2.9 to 3.6 | 1 of 3 |
| The same: sitting, standing up, picking up, putting down | 1.4 to 1.6 | 0 of 12 |
| Those four, with a different end to each act | 1.5 to 1.7 | 12 of 12 |
| Talking, with the hands higher and wider and the weight going from foot to foot | 1.9 | 3 of 3 |

Posture and speed were enough for walking and standing. For sitting, standing up and handling a thing they were not. There
the lively person now glances to each side, shifting their weight if they are standing, and the calm one takes one slow
look and settles. Looking went to 3 of 3 with a second look to the other side.

Speed also went up for those four and for the second try at looking, from 1.35 against 0.8 to 1.55 against 0.7. Neither
the glance nor the speed is shown to be the cause on its own. The amount of movement does not predict it: looking failed at about three times as much.

**Calm is slower and lower, not stiller.** A calm talker whose hips moved 6 mm a second and whose head turned 2.5 degrees a
second was marked stiff on all three characters. With the hips at about 20, the head at about 10 degrees a second and
fuller hand movements, none was.

## Limits

- One viewer. Two walks marked stiff on one page passed an hour later on another, so show a doubtful take twice.
- Both walks by the heavy character were still marked stiff after the elbows were freed.
- In the pick ups the hips were made to move with the reach. The viewer could not tell them from hips that stood still.
- All the lively characters end with the same two glances. Vary them before two share a scene.
- The heavy character's arms still hang wide in a walk.

The walks used [100STYLE](https://zenodo.org/records/8127870) by Ian Mason, CC BY 4.0. See
[a recorded walk](recorded-walk.md) for the method and [how a clip stands](clip-stance.md) for the stance.
