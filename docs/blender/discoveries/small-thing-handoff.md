# A small thing that jumped as it changed hands

Checked on 28 December 2026 with Blender 5.3 on the clay cast and on three private fitted bodies.

`pick_up` and `leave_small` sent the knuckles to the thing and then held it at the tip of the index finger. Nothing
measured the distance between the two. On the clay cast the thing jumped 18 to 20 cm in one frame. On three fitted
bodies it jumped 12 to 21 cm. Now it moves 1 mm on the clay cast and 2 to 4 mm on the fitted bodies.

What fixed it, and what did not:

- **Measure the thing, not the hand.** The wrist's key moves until the held copy is where the table copy stands.
- **Place the hand last.** Chest keys added after the hand's key bend the chest's path through that frame, and the
  hand goes with it (2 to 4 cm).
- **Take part of the correction.** The hand turns as the wrist moves. A full correction each time overshot for ever
  and stopped 1 to 3 cm out, which looked like an arm that was too short. 0.6 of it settles.
- **Key the fingers at the release.** With only the relaxed hand keyed later, they opened all the way to the table.
- **Come down from above with the palm flat.** An approach key that left the hand free to turn put a ball 5 to 7 cm
  into the table top. Going up over the edge on the way in and out keeps the forearm out of it.
- **Say how thick a round thing is.** Set the object's `radius` property (m) and it rests on the skin of the fingers.
  Without it the thing is held as a stick of chalk is.

Someone standing leans up to 12 degrees further when the arm runs out. If the fingers still stop 2 cm short it is an
error.

Limits: a person with a big belly still met the table's edge as they leaned, with the table 3 cm ahead of them. Leave
more room, or put the thing nearer the edge. A mug has its own path (`take_up`, `put_down`) and is not changed.

`tests/python/test_blender_small_thing.py` fails on the old code and takes a few seconds.
