# A small thing that jumped as it changed hands

Checked on 28 December 2026 with Blender 5.3 on the clay cast and on three private fitted bodies.

`pick_up` and `leave_small` sent the knuckles to the thing and then held it at the tip of the index finger. Nothing
measured the distance between the two. On the clay cast the thing jumped 18 to 20 cm in one frame. On three fitted
bodies it jumped 12 to 21 cm. Now a ball 56 mm across moves 1 to 4 mm (30 mm when
the clay cast's mitten puts it down). A thin stick moves 4 to 6 cm, because the
fingers round it stop at the table top.

What fixed it, and what did not:

- **Measure the thing, not the hand.** The wrist's key moves until the held copy is where the table copy stands.
- **Place the hand last.** Chest keys added after the hand's key bend the chest's path through that frame, and the
  hand goes with it (2 to 4 cm).
- **Take part of the correction, and keep the best try.** The hand turns as the wrist moves. A full correction each
  time overshot for ever and stopped 1 to 3 cm out, which looked like an arm that was too short. 0.6 of it settles in
  most places. Near the arm's limit it can still swing, so the target is held to the arm's length and the closest
  try is kept.
- **Stop at the table.** Bringing a stick exactly to its place put the fingers through the table top. The hand now
  stops when its lowest finger touches. Check it on every position that is kept, not only an exact one: near the
  arm's limit the search settled a few millimetres out, skipped the check and left a finger 4 cm in the table.
- **Give a short beat fewer keys.** The approach from above needs about 0.6 s. In a 0.4 s beat its keys fell on
  neighbouring frames and the hand jumped up to 22 cm, which the toolkit's check fails.
- **Do not key the hand's turn on every stop.** A turn keyed halfway home doubled how fast the hand spun.
- **Key the fingers at the release.** With only the relaxed hand keyed later, they opened all the way to the table.
- **Come down from above with the palm flat.** An approach key that left the hand free to turn put a ball 5 to 7 cm
  into the table top. Going up over the edge on the way in and out keeps the forearm out of it.
- **Say how thick a round thing is.** Set the object's `radius` property (m) and it rests on the skin of the fingers.
  Without it the thing is held as a stick of chalk is.

Someone standing leans up to 12 degrees further when the arm runs out. If the closest try is more than 4 cm
from the thing it is an error.

Limits: with the thing 7 cm in from a table's edge, the hand of a person with a big belly ran into the belly. At 10 cm it
did not. A mug has its own path (`take_up`, `put_down`) and is not changed.

`tests/python/test_blender_small_thing.py` fails on the old code and takes about 35 seconds.
