# Scenes, people, animals, objects

## Depth
- Four to six layers, each partly hiding the one behind. Going back, each is lighter, greyer, plainer and closer to the sky's colour by 8 to 12 points of lightness. The darkest dark and the sharpest edge belong to the nearest thing.
- Put something at the front that the frame cuts: a leaf, a railing, a shoulder, the lamp's top. Put one small familiar thing far off for scale.
- Detail at three sizes: big shapes you can name at thumbnail size, middle parts, and small marks. Cluster the small marks near the focus and leave calm areas empty.

## Light on a form
- Each part gets three tones, 8 to 14 points of lightness apart: lit side, own colour, shade. Shade shifts hue (yellow toward orange, green toward blue, skin toward red), never just toward black.
- The edge facing the light gets a thin bright rim; the far edge a thin dark one; a little of the ground's colour bounces into the underside.
- Anything standing on something has two shadows, both away from the light: a tight dark one where they touch (blur 4 to 6 px, 45%) and a wide faint one (blur 20 px, 25%). A blurred SVG shadow is cut in a straight line unless its filter has `filterUnits="userSpaceOnUse"` and a region bigger than the picture.
- At night the light source is the picture: paint its pool on the ground, its rim on every edge that faces it, and let the rest fall to a few close darks.
- Tubes, arms, tails, handles, pipes: stroke one path four to six times, wide and dark to narrow and light, each step nudged toward the light.

## People
- A smiling group facing the viewer is the stock picture. Give them something to be in the middle of, seen from where the viewer would stand to join in, with one person mid-gesture and the rest answering it.
- Unless the picture is about a person, a hand at work, a back, an over-the-shoulder view or a figure small in the scene tells it better than a full face. A round head with dot eyes and no neck is the look of nobody's hand.
- The whole figure, both hands and the full face showing, is the hardest thing there is to draw and tells the least. Pick the part that does the thing and fill the frame with it. One hard light from the side leaves half of them to the ground's own dark: an arm is then a lit edge, a face a brow, a cheek and a lip, and there is nothing left to get wrong.
- Where a neck shows it gives a drawing away first. From chin to collar is a third of a head, no more; from the front it is half as wide as the head, in profile it leans forward from the shoulders to the back of the skull. Then the arm: shoulder to elbow a head and a half, elbow to wrist a head and a quarter, the hand as long as the face from chin to hairline.
- Draw the whole body as one plain silhouette in its pose, and look at that before any clothes, hair or shading: head, neck, chest, hips and limbs in one outline. Parts drawn apart and pushed together leave a gap at the neck and a doll's joint at the shoulder.
- Set the height in heads first: 7.5 for an adult, 5 to 6 for a friendly illustration, 3 for a mascot. Then joints as points: shoulders 2 heads wide, hips 1.5, elbows at the waist, wrists at the crotch, knees halfway down the leg.
- Give the pose a line of action, one curve from head to the weight-bearing foot, and tilt shoulders against hips. A figure standing straight, facing front, arms down is a pictogram.
- Work out each joint as parent + length × (cos, sin), so nothing can come apart. Mirror to build, then change one side: two arms at one angle is a doll.
- Limbs taper: thigh 1.6 times the ankle. Draw each as one closed outline through its joints, not a sausage per bone. Sleeves and trousers end before the hand and foot and fold at the bend.
- Hands hold things, and are drawn from the thing outward: the handle, the palm behind it, the four fingers crossing in front with their tips curling out of sight, then the thumb closed over them. In small figures it is a mitten with the thumb apart. Up close it is a mitten, a glove or a cartoon fist, or the four fingers as one tapering block bent at the knuckles and cut by two or three dark lines; never sausages, never ball knuckles, and no finger ends in a flat dark stump. Hand and forearm are one outline, or a cuff covers the wrist.
- What is held decides the pose. Place the object first, true to how it is really used (which side faces up, what touches what, where the weight goes), then the hands on it, then the arms back to the shoulders, and the body last.
- On anything ridden, sat at or steered, place both hands on the grips and both feet on the pedals or floor first, then work each limb back to its shoulder or hip. Everyone on one road faces along it.
- Faces: eyes halfway down the head, one eye's width apart; nose base halfway from eyes to chin; mouth a third of the way below that. Turn a head in a scene toward what it is doing; a portrait may look straight out. In small figures the face is two marks or nothing. Up close the smile is closed or barely parted, with one plain band for teeth: separate teeth, brackets at the corners and a heavy lower lip make a puppet. The nose is one shadow down its side and two small nostrils; anything soft above the lip is a moustache. Glasses rest on the nose and their arms go under the hair.
- In a group, vary height, build, skin, hair and what each is doing; overlap them; have them look at each other or the work.

## Animals
- Start from the outline and the two or three proportions that say the species: a fox's wide cheeks, narrow muzzle and tail as long as its body; a hummingbird's bill as long as its head and swept wings; a cat's short face and ears set at the corners.
- Legs join the body inside its outline, with the elbow and the hock bending the right way. The far legs are darker and partly hidden.
- A body in motion is a held moment: choose the one where the legs are gathered or fully reached, not the middle, where they read as walking. The spine bends with it. Weight is high and near: heavy muscle to the elbow and stifle, then thin straight bone, then a small foot; a leg as thick at the bottom as at the top is a toy's. Low and close, with spray, dust or grass over the feet, beats a side view at eye level.
- Fur and feathers: break the outline with a few pointed tufts where the form turns, then a few strokes along the growth inside. Not hairs all over.
- The eye carries it: dark, a lid line, one glint on the side of the light.

## Isometric
- Project everything with one function: `x' = (x - y) * .866; y' = (x + y) * .5 - z`. Tops lightest, one side the base colour, the other side dark. Sort by `x + y + z`.
- Build one good crate, shelf, person and vehicle and reuse them with small differences. Cut the front walls away, let one part break the block's edge, and fill the frame.

## Cities, forests, crowds
- Use a grid in perspective and a function that varies height, width, colour and lit windows by seed. Group into blocks with streets between. Three or four real landmarks, drawn with care, make it that city.
- Vary by cluster, not evenly: dense here, a gap there. Fade by distance.
