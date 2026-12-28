# Check how a clip stands before using it

28 December 2026. Blender 5.3 on a laptop. Numbers from the bones, then two stills of each character.

A free talking clip was put on three fitted characters. The feet stayed planted, the hands reached their targets and
nothing went through the body. All three still looked ready for a fight, with bent knees and feet far apart. The
checks ask about contact. None of them asks how the person stands.

The clip was made for a game and its own skeleton stands that way, with the straighter knee bent 18 degrees. Our rig,
which rests with bent knees, took that to 30.

## Measure the clip first

Read these from the clip's own joints before fitting it to anybody. They take seconds.

- **The bend of the straighter knee.** Take the smaller of the two on each frame, then the median.
- **Feet apart.** The distance between the ankles, measured along the line through the hip joints, over the distance
  between those joints. Measured along the room's axis instead, a clip that turns gives a wrong answer.
- **Pelvis height** as a share of its height in the rest pose.

These clips are from [Mesh2Motion](https://github.com/Mesh2Motion/mesh2motion-app), marked CC0.

| Clip | Knee bend | Feet apart | Pelvis height |
|---|---:|---:|---:|
| `idle-talking`, `idle-a`, `idle-foldarms` | 17 to 18 degrees | 2.41 to 2.42 | 0.96 |
| `greeting` | 0 | 1.76 | 0.99 |
| `turn-right-90` | 0 | 0.95 | 1.00 |
| `walk` | 28 | 0.97 | 0.97 |
| `walk-relaxed` | 34 | 1.16 | 0.94 |
| `walk-female` | 15 | 1.17 | 0.98 |

A name says little: `walk-relaxed` bends the knee more than plain `walk`.

## Stand it up

For a clip that stays in one place:

1. Raise the pelvis by its usual drop below the rest pose.
2. Find how far each foot usually stands outside its place in the rest pose, and move it in by that much. The feet end
   under the hips. Leave the distance ahead alone.
3. Check the character's own standing height. A leg set to 0.985 of its full length has a knee bent 20 degrees,
   because the bend grows fast near straight. At 0.996 it is 10.
4. Plant the feet in their new places.
5. Lower the pelvis where a leg cannot reach, easing into the last 1.5% of its length. A hard limit can make the knee
   snap. Easing from 3% left it too bent.

The talking clip, before and after, on three characters:

| Character | Straighter knee | Feet apart |
|---|---:|---:|
| Slim | 31 to 16 degrees | 2.73 to 1.29 |
| Athletic | 30 to 11 | 1.98 to 0.81 |
| Heavy | 31 to 19 | 1.62 to 0.87 |

Contact, reach and skin stretch stayed within their limits. The upper body and hands kept their movement.

## Where it stops working

The same change made walks worse. On three characters and two walks the knee straightened by 7 to 13 degrees, but its
sharpest change of speed between frames grew in all six. A crouched walk is crouched all the way through the step. Use
[a recording of a person](recorded-walk.md) instead.

The numbers do not say whether a stance suits the character. Look at it from straight ahead as well as from the
film's camera.

Easing a limb into full reach is an idea read in [Humanoit](https://github.com/azakhary/humanoit) (MIT). The numbers
here are our own and no code was copied.
