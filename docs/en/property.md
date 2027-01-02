# Property

[Deutsch](../grundstueck.md) · **English**

The **Property** view shows your house with its roofs and PV arrays, garage, carport, fences,
trees and devices as a 3D scene in real sizes and with the real compass direction. The live
values lie on top: what each roof face delivers right now, where the energy flows, how full the
battery and the car are. Light, shadows and sky follow the real position of the sun at your
place. From the same scene Sunflow computes what shades the modules over the year and estimates
the yield, also for PV arrays you are only planning. Once you draw the rooms, you also see how bright
it is in the house and what planned modules change about it.

![Property](../images/en/property.png)

> The page is a prototype. The pictures here show an example property. If you do not need the
> page, hide it under [Settings → Display](settings.md#display); the scene stays saved.

## Looking at it

On the first visit Sunflow proposes a scene from your configuration: a house with the roof faces
of your PV forecast, plus batteries and wallboxes. It is stored only once you adjust and save it
under "Edit".

- **Labels** at the left and right give each object's value: power of the PV arrays, charge and
  power of battery and car, the house's consumption, import or export at the grid. Planned PV
  arrays show their kWp. A dashed line leads from the label to its object. A click on a label
  folds it to one small line and unfolds it again; the browser remembers that per property. In the
  editor a label can also be set small for good.
- **Dots on the lines on the ground** show where the energy flows. PV arrays and a battery run
  through the inverter of their device when the scene shows one; it passes on what arrives on its
  AC side (PV less what the battery takes). Everything else runs straight to the house connection.
- **Moving the view**: dragging empty space or an object not selected shifts it, the right mouse button turns and tilts it,
  the mouse wheel (towards the pointer) or two fingers zoom. On a phone, twisting two fingers turns the view, sliding them up or down
  together tilts it. It turns and zooms around the spot between the fingers, with mouse and buttons around the middle of the picture.

The toolbar below the scene, from the left:

| Button | Effect |
|---|---|
| Turn view left / right | turns by a quarter turn |
| Full screen (top right, in the editor beside "Done", on a phone under "More") | shows the property alone on the whole screen, when viewing and when editing. The button or Esc ends it. Where the browser allows no full screen (on an iPhone, for example) the property fills the window |
| Zoom in, Zoom out, Show everything | zoom; "Show everything" brings back the starting view |
| View from above (plan) / 3D view | switches between the plan from above and the 3D view. Inside a house the four views of the floor are here |
| Look into the house (only with rooms drawn) | shows a floor from inside, "From outside" at the top of the scene or Esc leads back (see [Looking into the house](#looking-into-the-house)) |
| Measure | two clicks in the scene measure between two points: length, horizontal distance, height difference and compass direction. Corners of objects snap; a third click starts anew, Esc or the button ends. Nothing is saved. The floor plan inside a house has measuring tools of its own |
| Show / hide the lines to the labels | the lines from the labels to the objects; each browser remembers the choice |
| Open with this view (editor only, under "More" on a phone) | keeps direction, tilt, zoom and the part of the plot as shown now; the map opens with them and "Show all" returns to them. Saved with the property |
| Trees (editor only) | hides the trees, so they are not in the way while editing. They are left out of the editor's picture only: when viewing they are there, and all calculations include them. Placing a tree shows them again; each browser remembers the choice |
| Objects, settings, labels (editor only) | hides and shows the palette at the left and the settings at the right, for more room in the scene; in the editor the labels are off at first and can be shown here. Each browser remembers the choice |
| Grid (only while editing) | objects snap to 25 cm; Ctrl while dragging to 2.5 cm, Alt places freely |
| Sun's position: day and time | shows light and shadows for any day and time |
| Shade and light | computes and shows what shades the modules (see [Shading and yield](#shading-and-yield)) and how much light the windows get (see [Light on the windows](#light-on-the-windows)) and the rooms (see [Light in the rooms](#light-in-the-rooms)) |
| How to use | the mouse and key commands in short |

On a phone the less common buttons are under "More", inside a house also turning, "Show everything" and measuring.

### The sun on another day

"Sun's position: day and time" opens a panel with a date, a slider for the time and the four days
20 March, 21 June, 23 September and 21 December. "Play the day" runs the sun through the day,
"Back to now" returns to the present. Shadows, light and the trees' leaves follow the chosen day;
below are the sun's height and direction and the times it rises and sets. The choice is not saved.

## Editing

![Editor](../images/en/property-edit.png)

"Edit" at the top right of the scene (on a phone the pencil in the bar below) opens the palette on the
left and the settings on the right. The editor uses the whole width of the window.

1. **Place**: choose a symbol on the left and click into the scene. House, garage and others come
   with templates (e.g. detached house, town villa, bungalow, L-shaped house); trees can be set
   several times in a row. Esc cancels.
2. **Select and move**: the selected object shows in yellow how far it is to the next object or
   the plot's edge in all four directions. Clicking an object selects it; only the selected object moves
   when dragged. Dragging any other object moves the view. "Done" in the note at the top, the × in the
   properties or Esc clear the selection.
   With Ctrl (Mac: Cmd) and a click more objects join the choice or leave it; dragging, the arrow
   keys and Delete then act on all of them, a plain click chooses one alone again.
   **Single parts of a building**: with the house selected, a second click on a window, door, light well,
   roof window, dormer, array of modules or wing chooses that part. It is marked in yellow and its settings
   open on the right; on a phone "Settings" in the hint at the top leads there. Esc or a click on the wall
   leads back to the whole house. For a window Sunflow placed by itself its facade opens; only a click in
   there makes it one of your own.
3. **Size and rotation**: the yellow dots on its edges drag the size, the white dot in front
   turns it. Width and depth in metres stand beside the edges.
4. **Details**: the settings on the right belong to the selected object, or to the property
   itself when nothing is selected.
5. **Save**: "Save" stores the scene, "Discard" returns to the stored one, "Done" closes the
   editor and asks first when changes are still open: save, discard or keep editing. "Earlier version" brings back the version before the one last saved; Sunflow keeps up
   to 20. When something cannot be saved as it is, the reason stands beside it.

| Key | Effect |
|---|---|
| Arrow keys | move the selected object by 25 cm, with Shift by 1 m |
| Ctrl+D | duplicates |
| Del | deletes the selected object or the chosen part of it |
| Ctrl+Z, Ctrl+Y | undo, redo |
| Ctrl while dragging | snaps finely: a tenth of the grid (2.5 cm, 1.5° when turning) |
| Alt while dragging | places freely instead of on the grid |
| Esc | cancels, leads from the part back to the whole object, ends the full screen when nothing is selected any more |

In a facade the keys are for the chosen window: the arrow keys move it by 5 cm (Alt: 1 cm), Del removes
it, Esc ends the choice.

### Objects

| Group | What there is |
|---|---|
| Building | house (gable, hip, shed or flat roof), garage, carport, garden shed, balcony, awning |
| Energy | battery, inverter, wallbox with the car, grid connection, loads, PV fence |
| Garden | deciduous tree and conifer, fence, hedge, path, terrace, pond/pool, flower bed, raised level, stairs, ramp, slope |
| Surroundings | street, neighbour's house, obstacle |

Every object can be bound to an **entity from Home Assistant** under "Device and energy"; its
label then shows the entity's state (a temperature, a switch, a meter). An awning with a `cover`
entity is drawn as far out as it really is. The **heat pump** in the palette is a load shaped as an
outdoor unit; bound to its device it shows the power.

A **balcony** sits with its back edge on the wall: the height of its floor, its depth, cantilever
or on posts, a railing of bars, glass, perforated sheet, a low wall or none. An **awning** hangs
without posts on a wall or balcony: height, projection, tilt and how far it is out. Both cast
shade. An awning bound to its `cover` entity follows its position.

Under **"Control by Sunflow"** Sunflow moves a bound awning itself, off by default:
- **dry run**: Sunflow decides and only tells what it would do (in the editor and the App's log),
  without moving it. So the control can be watched first.
- **on**: Sunflow moves it through the `cover` entity, but only while Sunflow controls at all.
  If Sunflow moved it out and the control ends (switched off, App stopped or updated), it rolls it in
  once: nobody watches the wind after that.

Wind and rain come first: from the set wind speed (wind or gusts) or with rain it rolls in and stays
in a while after wind. The values come from the weather entity (without one of its own, planning's)
or from an own wind and rain sensor; while that one says nothing, the weather entity counts. If it has
no wind value either, the awning rolls in after a quarter of an hour and stays in. By the sun it goes out when the sun stands high enough in front
of it (the awning's front shows its direction) and the weather is sunny or partly cloudy, if wanted
only from a temperature on; once the sun is gone it rolls in. Both only after a few minutes, so
passing clouds move nothing. Moved by hand, Sunflow leaves it alone for a few hours – wind and rain
still roll it in. The settings apply once the property is saved.

A deciduous tree has a **crown shape** (oval over the crown's whole height, round, cone or column),
the **crown base** where its **branches** begin, their number and **spread**. Ever finer branches
fork off them out to the edge of the crown; in winter the tree shows them bare at full height. For
the shade the crown counts as a body of its shape with the light it lets through with leaves
(15 % by default) and without (60 %, the twigs hold back the rest).

An object's settings are in folding sections:

- **Device and energy**: which of Sunflow's devices the object shows (battery, inverter, wallbox, load),
  and for buildings "Energy meets here (house connection)": that is where the lines of the energy
  meet.
- **Position and size**: position "left ↔ right" and "back ↔ front (street)" in metres from the
  plot's centre, positive to the right and towards the street; the height is a setting of its
  own. In the JSON under "Advanced" and over MCP the two are `x` and `z`, as in the scene's 3D
  library, where `y` points up. Then rotation, width, depth, height or floors. For buildings the
  height of a floor or the **wall height up to the eaves** (spread evenly over the floors); below it
  the heights of eaves and ridge. Floors of different heights go under "Advanced" (`floor_heights`).
  A flat roof has a **parapet** with height and thickness, which shades modules near its edge. Paths and areas can
  be a polygon or a line; you drag their points in the scene, the plus between two adds one, a
  double click removes one.
- **Height and slope** (paths and areas): an own height above the ground around, an own slope and
  the edge (embankment, natural stone wall, concrete wall, wooden palisade). That makes raised
  levels, banks and hollows; what stands on the area stands at its height.
- **Appearance**: colours, wall surface and ready-made styles (modern, classic, brick, Swedish
  house, country house, exposed concrete).
- **Roof**: shape, ridge direction, pitches and roofing.
- **PV arrays**: see below.
- **Rooms**: "Draw the floor plan" opens the [floor plan](#rooms-in-the-floor-plan) (also "Rooms" at the
  top of the scene).
- **Windows and doors**: the facades with their openings, see [Windows and doors](#windows-and-doors).
- **Wings**, **Dormers, roof windows, chimneys**: parts of a building with
  their own sizes. Wings have their own roof and can carry PV; modules keep clear of dormers, roof
  windows and chimneys.
- **Label**: whether the object has a label and on which side it stands.
- **Advanced (all settings)**: everything as JSON, checked by the backend.

### Windows and doors

The section "Windows and doors" shows a facade seen from outside, its side chosen above. At first Sunflow spreads
windows by itself; a click on one makes all of that side editable, "Wall without windows" leaves it empty. Wings
have windows of their own; their sides, roof surfaces and pitches are called by where they look (the front is the
street).

- **Placing**: a click on one of the **ready ones** (one or two casements, full height, glass door, ribbon, glazing
  bars, arch, round, gable triangle, roof slope, front door without and with glass, garage door) places it at the
  next free spot.
- **Moving and sizing**: dragging moves a window and catches at the edges of the others (Alt: without), the dots on
  its edges size it, "Closer" zooms in. A window stays in its wall and leaps over places a wing stands in front of
  (drawn grey). By keyboard, Tab goes from window to window and Enter chooses.
- **Sizes** may be typed in metres, centimetres or millimetres (1.2, 120 or 1200); what does not fit the wall
  becomes the nearest possible value. Width and height mean the **opening in the wall**, from reveal to reveal, not
  the pane: Sunflow takes off the frame itself for the light. The depth of the reveal tells how far the glass sits
  in the wall.
- **Place**: easiest are **To corner left** and **To corner right**: the distance from the opening to the outer corner
  of the wall, to be typed in the floor plan, too. The **distance from the middle** runs from the middle of the wall
  (outer size) to the middle of the opening, seen from outside: to the right positive, to the left negative. A floor
  above the last one means: in the gable.
- **Shape**: a rectangle, an arch, round, pointed (up to a triangle), slanted to the left or right, or an **own
  outline** with corners to drag; a dot at the side sets how high the shaped top is. Casements and panes divide the
  glass.
- **Glass in front doors and garage doors**: "Strip", "Upper half" and "All over" are starting points; its width,
  height, lower edge and place sideways are set freely after. This glass lets light into the room behind it, too.
- **Copying and naming**: a window can be copied beside itself or to the other floors. A name ("Kitchen", say) helps
  in the list of the [light](#light-on-the-windows).

### Rooms in the floor plan

![Floor plan](../images/en/property-rooms.png)

"Draw the floor plan" at the house or "Rooms" at the top of the scene opens it. The plan shows a floor from above with the front (the street) at the bottom. A floor starts as a single
room, walls divide it. The facades' windows and front doors are drawn already, wings belong to it.

- **Wall**: a click in a room puts a wall straight across it, from the wall nearest to the pointer. The
  preview shows both rooms' measures first. Or **drag the wall** the way it is to run: straight on to the
  next one; led round a corner it cuts off a part of the room, for a guest toilet say. The other walls stay
  where they are. Name the new room right away at the side, a click on a suggestion will do.
- **Door**: a click on a wall puts a door there, as a glass door or an open passage if you like; in an outer
  wall it becomes a front door. "Opens into" sets the room it swings into, "Swap the
  hinges left/right" ("front/back" in a wall running the other way) puts them on the other side. In a glass door and in the front door the **glass** can be sized and
  placed, in a glass door sideways towards the handle; without that a glass door is glass all over.
- **Window**: a click on an outer wall puts a window there. Its kind, width, height and sill height are at
  the side, its shape is set in the facade.
- **Stairs**: a click in a room puts stairs along the nearest wall, the lowest step where you clicked. Or drag a
  rectangle from the lowest step on: its shape settles whether they run straight, in an L or in a U. More under
  [Stairs](#stairs-in-the-house).
- **Select**: click a room, wall, door, window or staircase and change it at the side, or drag walls, doors,
  windows and stairs to their places.
- **Outer wall**: a click on an outer wall (tool "Select") shows its thickness. Every side can have its own: where
  another house stands right against it, it mostly has no insulation and is thinner. The outer size stays, only the
  rooms behind it change theirs.
- **Inner wall**: every inner wall can have its own thickness too, a load-bearing one 24 cm, say, and a light one
  7 cm. It counts for the whole wall as far as it runs straight on. Its middle stays where it is, the rooms on both
  sides change by half each.
- **Open kitchen**: click the wall between kitchen and living room and choose "Open: no wall, two rooms". Both keep
  their name and area, nothing stands between them any more, and light passes. It opens the stretch up to the next
  wall that meets it; "Put a wall in" takes it back. "Join: a single room", in contrast, leaves one room with one
  name.

Walls move in steps of 5 cm and catch at other walls (Alt: to the centimetre). The arrow keys move what is
chosen, on a touch screen the "1 cm" buttons do; Delete removes it. A chosen wall shows the clear distance on
both sides, a room its width and depth: **type a number from your building plan** and the wall moves there.
It may be in metres, centimetres or millimetres (3.76, 376 or 3760); when it does not fit, you are told how
much is possible. Removing a wall joins the rooms, which also makes L-shaped ones.

A wall that runs straight on along several rooms moves as a whole. To move only a part of it, choose for example
**only at "Bath"** under "Moves" at the wall: the rest stays, with an offset between them. This goes for dragging,
the arrow keys and typed numbers. At the sizes of a room the tick "Only at this room, the rest of the wall stays"
does the same.

For a room between two inner walls you choose below the number **which wall moves** ("left" or "right", "back" or
"front"). It is marked in the plan, and the text below names the rooms that change with it. Chosen beforehand is the
side whose sizes you have not typed yet, or typed longest ago: what you just took from the building plan stays. The
floor plan remembers this while it is open. The outer size of the house never changes with it.

With nothing chosen the side lists all rooms with their areas, and how thick outer and inner walls are.

From the first floor on the walls below show dashed, "Take over the walls of …" copies them. When the house
or a wing changes its size the rooms follow. A room that no longer finds a place is named beside "Save"; with
a size that fits it is back.

#### Attic

"+ Attic" right of the floors (or "Add an attic" at the house) makes the space under a pitched roof a floor. It is divided
with the same tools. Its height follows from the shape and pitch of the house's roof:

- **Blue lines** show where it is 1 m (dotted) and 2 m high. Dormers and roof windows show in the plan; they are still set
  at the house under "Dormers, roof windows, chimneys".
- Areas are **living space**: below a height of 1 m nothing counts, up to 2 m half. A chosen room tells the area of its floor,
  too.
- **Knee wall**: how high the outer wall stands above the floor before the slope begins. It comes on top of the floors, so the
  house gets higher. Where the house has a wall height up to the eaves it stays as high, and the floors below get lower.
- **A level ceiling at the top**: where it is not open up to the ridge.
- **Windows** go into the gable walls. When the number of floors changes the attic moves along.
- Stairs on the highest full floor now lead up to it and have their opening there.

The 3D view cuts the roof off and shows the slopes where they are lower than the cut. Wings have no attic of their own. The
sun falls on the floor through gable windows, roof windows and dormers; "[Light in the rooms](#light-in-the-rooms)" tells how
bright it is up there.

#### Basement

"+ BF" left of the floors (or "Add a basement" at the house) puts a basement under the house. It is as large as the
ground floor with its wings and is divided with the same tools; the walls of the ground floor show dashed and can be
taken over. With nothing chosen the side has the **height up to the ground floor** (from floor to floor) and the
thickness of the basement's outer walls, where it differs from those above.

- **Under a part of the house only**: divide off the part without a basement with a wall, click it and tick "No
  basement here". It is hatched then and does not count as area.
- **Stairs**: draw them in the basement, the ground floor gets the opening by itself.
- "3D" shows the basement from inside, without the ground above and around it.

The basement changes nothing about the shade on the modules. How bright it is stands with the rest of
the house under [Light in the rooms](#light-in-the-rooms). "Remove the basement" takes it away with its rooms, stairs, windows and doors.

##### Basement windows, light wells, courtyards and outside stairs

Windows and doors go into the basement as into any other floor: in its floor plan with "Window" and "Door", or in the
view of the facade by "In the basement". The facade then also shows the basement and the line of the ground. A window
that lies lower than the ground in front of it gets a **light well** with a grating by itself; on a slope it lies free.
With it chosen, everything in front of it can be set:

- **Templates**: light well, outside stairs and sunken courtyard to start from; every dimension can be changed after.
- **Dimensions**: width, how far it reaches away from the house, shift to the side, how deep its floor lies below the
  lower edge, rim above the ground and height of the railing (0: none).
- **Shape**: rectangular, half round or with cut corners. "Wider at the top" lets the walls lean outwards, in front and
  at the sides.
- **Cover**: grating, glass, lid or open.
- **Walls and floor**: concrete, natural stone (both also white or in a colour of your own) or planted; the floor paved, lawn or a bed. Planted and wider at the top
  they become the bank of a courtyard.
- **Stairs**: to the left, to the right or away from the house, with width, tread depth and number of steps. Without a
  number there are as many as make each about 18 cm high.

Well, courtyard and stairs belong to their window or door and move along with it. Other openings standing in one share
it; plain light wells that touch become one. "All automatic" takes the own settings back. Paths drawn as a line are not
cut out at a well.

#### Stairs in the house

Draw stairs on the floor they start from. At the side you choose their form (straight, L-shaped, U-shaped,
spiral), turn them, swap top and bottom, and take angled steps or a landing in the corners. Sunflow works out the
steps from the height of the floor. If your building plan says "16 x 17.5/28", type the 16 and the 28 and the
stairs get the length that goes with them.

The floor above gets its **opening** by itself: it is drawn there, does not count as area of the rooms, and a
click on it leads back to the stairs. When a wall the stairs stand at is moved, they go along. If something does
not add up it says so beside the stairs, such as steps that are too steep, no room before the lowest step or a
wall over the opening. These are hints for drawing, no check against building regulations.

#### Tracing the building plan

"Add the building plan" (on an empty floor "Add a picture") lays a photo, a scan or a screenshot of your building plan under
the floor plan. On a computer you can also drag it in or paste it (Ctrl+V), on a phone use the camera. Sunflow
asks which side is the front and how large the house is according to the plan. Then you pull the corners of the
blue house onto the corners of the house in the picture: for a scan two opposite ones are enough, a photo taken
at a slant needs all four. When the blue walls lie exactly on the outer walls, trace the lines with the tool
"Wall", the long ones first. Type the measures from the plan afterwards: the figure counts, even if the wall then
lies beside the line.

- If the sheet shows several floors, take the picture along for the next one; one corner is usually enough then.
- If the house had the wrong size so far, it gets the plan's measures in the 3D view, too. Rooms, windows of your
  own and wings go along in proportion.
- At first Sunflow only spread the windows, over the plan they are dashed. With the tool "Window" you take them
  all away and put them where they are in the picture.
- "View" shows the picture as it was taken, to read figures for example. The round button at the edge of the
  drawing hides and shows it.
- A photo from the phone soon appears on the computer, too, when the same floor plan is open there. The house has
  to be saved for that.
- Open a PDF yourself and take a screenshot of it. Not every browser reads HEIC photos from an iPhone, a
  screenshot helps there as well.

The picture stays in your Sunflow: it is part of Home Assistant's backup, but not of the export, and assistants
do not get to see it. The browser already removes where and when the photo was taken. "Remove the picture"
deletes it, the rooms stay; it also goes with the property.

#### Looking into the house

![A floor from inside](../images/en/property-inside.png)

"3D" in the floor plan or "Look into the house" at the bottom of the scene shows the
floor like a doll's house. At the top you choose the floor; "From outside" or Esc leads back. While editing, "Edit"
beside it opens the floor plan of this floor. What would be in the way is left out: roof, upper floors and the surroundings are hidden, walls towards the viewer
are cut low. All of them still cast their shadows, planned modules and awnings too. So
[the sun on another day](#the-sun-on-another-day) shows where it falls on the floor at which time. Closed
inner doors let no light through; glass doors (as far as they are glass), passages and the opening above stairs do.
The ground outside stays without shadows, since the things casting them are not in the picture.

In the toolbar below you switch between four views:

- **Low walls**: the walls towards the viewer and those between rooms are cut low, so you see into every room.
- **Full walls**: all walls at their full height, with windows and doors. Turning and tilting shows what is behind them.
- **View from above**: the floor from above, with the size of each room (in the attic its living space).
- **Floor plan**: the drawing with walls, doors, windows and stairs, the outer measures of the house and the size of each
  room. Nothing is changed here; dragging moves it, the mouse wheel or two fingers zoom.

![Floor plan with all measures shown](../images/en/property-plan.png)

In the floor plan the button with the dimension arrow shows and hides the measures of rooms (where they are rectangles), windows and doors. "Measure a
length" measures between two points, "Measure an area" (on a phone under "More") between any number of corners until you
click the first one again. The points catch at corners, walls and openings; with Alt you set them freely. Esc first removes
the measure begun, then the finished ones, then ends measuring. None is saved.

The browser remembers whether the walls are low or full and whether the additional measures are shown.

#### Connecting rooms with Home Assistant

A room can show what Home Assistant knows about it. Where rooms are called like areas in Home Assistant, the floor plan
offers "Connect the rooms". Otherwise choose the room and its **area** under "From Home Assistant". The 3D view then says at
the room:

- temperature and humidity,
- how many lights are on; the room's floor then glows warm,
- whether a window or door is open and how far the shutters are open.

On narrow screens only temperature, humidity and open windows are told.

What is as usual (lights off, windows closed, shutters up) is not mentioned. Where an area has several thermometers Sunflow does not
guess: it takes the one set as the area's temperature sensor in Home Assistant, or the one you choose here under **"Add an
entity"**. A chosen entity stands for all of its kind from the area; others, such as a CO₂ sensor, are shown as well, with name and
value. Entities alone do, too, without an area. Nothing is switched.

### Lines

Without anything set, a line takes the short way with one bend. A click on the line selects the
object it comes from. With an object with energy
selected, the scene shows the points of its line: dragging the line lays a new point there and moves
it, the plus on a piece adds a point, points can be
dragged, and the one clicked last is removed with the red button or the Delete key. That way the
line follows the real cable, for example along the street instead of through the gardens. The green square at the selected object is its connection point, where the lines leave or reach it, such
as the house connection in the cellar. It can be dragged; a double click or the Delete key resets it to
the middle of the side facing the line. With a device selected, another green square sits at the end
of its line at the house or inverter: with it each line can be laid to a place of its own there. The line
is for display only.

### PV arrays

A PV array lies on a surface of its object: a roof side, a facade or a fence. On racks (the array's "Tilt"
above 0, then "Direction of the racks" and "Row spacing"; in the JSON `tilt`, `facing`, `row_spacing`; "Modules one above the other per rack", `stack`, puts e.g. two landscape modules on one rack) the modules have their own tilt and direction, on flat roofs as
on sloped ones, for example a flat shed roof with modules facing both ways. `facing` counts clockwise
from the object's front (90: to its left, 180: to its back). `offset_up` puts the
first row exactly that far above the eave, on a flat roof that far from the roof's edge the modules
face; `columns` gives the modules per row, `offset` moves them sideways, `row_spacing` sets the distance from row to row (unset:
with room for the shadow at a low sun). With modules lying flat (tilt 0) a row spacing above the module's
height leaves room between the rows, for example a walkway. The row spacing counts centre to centre.
"Gap between modules in a row" (`column_gap`) is the free gap between the modules of a row; unset,
they lie side by side with the narrow module gap (`gap`). Rows standing back to back and facing opposite ways are two
arrays with the same row spacing. An east-west tent on a flat roof is two arrays with `facing` 90
and 270 whose `offset_up` makes their backs meet in the middle. A surface can carry several arrays.

Lying flat on a sloped roof, modules may **stick out** past its edge: past the eave and the ridge up to the
middle of the module, past the verges up to 30 cm. This only happens where you set it so ("Rows", "Modules
per row", "Offset", a negative distance from the eave, or dragging with the mouse), or where not a single
module would fit otherwise. The editor then tells how far they stick out at which edge. They do not
stick out past the slanted edges of a hip roof.

On a **fence or privacy screen** the modules lie flat on the chosen side ("Facade/side front" or
"back"), or they stick out from it like a **canopy**: set "Canopy: tilt" above 0 (measured from level;
`tilt` in the JSON). The canopy slopes down away from the fence; with "rises away from the fence"
(`rising`) it rises outwards and the modules face back over the fence. It is fixed to the fence's top
edge, or at the height "Fixed to the fence above its lower edge" (`offset_up`), also by dragging it with the
mouse. Without rows or a number of modules it is one row deep. Rows that would reach below the ground
are left out. For both sides at once add two arrays. Bifacial modules on a canopy count their rear side
at 60 %.

The same works on the **facade of a building** (a garage too): with "Canopy: tilt" above 0 the modules
hang off at an angle. Without a height they are fixed to the roof's edge, out on the overhang (on a shed
roof at its high back edge; on gable ends and flat roofs at the wall's top); sideways they then reach as far
as the roof's edge, past the wall. With "Fixed above the
facade's lower edge" they hang on the wall at that height.
Under a shed roof the back facade reaches up to the high eave, also for modules flat on the wall. The
roof's overhang, balconies and everything else in the scene shade the canopy like any array.

- **Forecast plane** ties the array to a plane of your PV forecast. The live values depend on it,
  and so does the comparison with what Sunflow learned. Sunflow shows direction and tilt "in the
  model" beside those "by the forecast"; if they differ, the north direction, the rotation or the
  roof pitch is wrong, or the forecast's own data is. When another array of the same plane lies as the
  forecast says, the differing one counts as an array with a direction of its own (a canopy on the
  optimizers of a roof string, say): then a note shows instead of the warning.
- **Modules**: a type from the list (e.g. 54 cells, 425 Wp) or own sizes and power, portrait or
  landscape, the number, rows and modules per row. "Number and strings from the configuration"
  takes over what Sunflow already knows of the plant. The **cell colour** only changes the look; a
  module from the device catalog brings its own if the data sheet names it.
- **Modules from the device database**: "Search the device database" finds a module by
  manufacturer and model. **"Advanced search"** opens a window with filters such as power, size,
  weight, cell technology, colours, snow and wind load, warranty and tests, with pages. On a computer the
  hits stand in a table sorted by a click on a column, on a phone in a list.
  A value the data sheet does not state does not meet its filter. Which filters appear is up to the
  device database; an older one only knows text and power.
- **Place**: the blue handle on the array moves the block of modules on its surface.
- **Strings**: sections assign the modules to strings. They are counted row by row from the
  bottom left; a section without a number takes the rest. Without sections the strings of the
  forecast plane apply.
- **planned (not installed yet)**: the array does not exist yet. It is drawn lighter, takes no
  part in the live values and gets a yield estimate with the shading. That way a plant or an
  extension can be tried out before it is bought.
- **someone else's plant (only casts shade)**: the modules are not part of your plant, for
  example on a neighbour's roof. They are drawn and cast shade, but get no yield, no string and
  no live values, and are left out of the sums.

### The property

With no object selected, the right side shows the property:

- **Compass direction**: where the back of the property points (0 north, 90 east, 180 south,
  270 west). Sun, shadows and the orientation of every PV array follow it.
- **Location (GPS)**: "Same as Home Assistant", "From a zone", "Own location" with latitude and
  longitude, or the location of the device in your hand. Also the height above sea level, the
  yield of an optimal array at the place, the [climate data from PVGIS](#climate-data-from-pvgis)
  and the **far horizon**: per compass direction, how many degrees mountains, forest or houses
  outside the scene rise above the horizon. "Propose the horizon from the measurements" enters
  what Sunflow learned: up to which height of the sun in each direction all forecast planes stay
  dark under a clear sky although the sun stands in front of them. It needs planes with at least
  two months of history that know a high sun too. What the scene shades itself (by the "Shade and
  light" computed last) is left out: the proposal holds only what the scene does not
  explain. It is to be checked: near trees or houses that shade all planes at once and are missing
  in the scene count too. What shades one plane only counts as near and is left out.
- **Shape and size**: a rectangle with width and depth, or a free shape whose corners you drag in
  the scene (the plus adds a corner, a double click removes it). Each edge gets its border: hedge,
  fence, wall or none. The edges show their length. A click on a border in the scene opens these
  settings and marks its field.
- **Terrain**: the ground's cover, an even slope in percent with its direction, and **free
  terrain** from height points: a click into the scene sets a point, dragging moves it, Shift+drag
  raises and lowers it, a double click removes it. The ground passes through all points and runs
  smoothly between them; with "linear" it runs straight between neighbouring points, and each
  point shapes only its surroundings. Borders, paths and buildings follow it; buildings stand
  level on a base.
- **Height lines**: choose "Lines" in the note at the top and click point by point; "Line done" or
  Esc ends it. Along a line the ground has its height (at first the ground's height at its first
  point). You drag its points, the plus adds one, a double click removes one; Shift+drag raises
  and lowers the whole line, and its height is also in the list under "Terrain". With height
  lines the ground always runs straight: two lines a metre apart at 0 and 1 m give a ramp, three
  (0 m, 1 m, 0 m) a bank, four (0, 1, 1, 0 m) a bank with a flat crest. Beyond the outermost line
  the ground goes on at its height.
- **Light and display**: brightness at night and by day, quality (low for weak devices), stars
  and moon (the moon where it really stands, with its phase), the **sun's path** of the day as an arc over
  the plot with a dot each full hour and the sun on it (so the directions show at a glance), seasons on trees and lawn, snow on the modules, and the **motion of the energy**:
  "smooth" (the default) draws 30 times a second, "calm" 12 times, "off" shows the lines without motion and puts
  no load on the computer or tablet.
- **Objects**: all objects of the scene, to select them.

Below:

- **Propose again from the configuration** replaces the scene with a fresh proposal.
- **Save as a file** downloads the property with all its objects as a JSON file, to keep or to
  pass on. The file also holds the location if one is entered.
- **Load from a file …** replaces this property's scene with the one from such a file. Sunflow
  checks it first; if something does not fit, everything stays as it is and the message names the
  place. It is stored only with "Save", and "Undo" brings back the scene before.

### Several properties

If your devices are spread over several properties (house and a garden plot, a second building),
each gets its own scene with its own compass direction and location. The plus beside the name
adds another one in the editor (12 at most), "Delete this property …" removes one. You switch in the
menu at the top: the tab "Property" then carries the name of the one shown, a click on it opens the
list of all. In the editor the tabs above the scene switch too.

When a property has a location of its own, learning and planning reckon the sun for the forecast
planes of its PV arrays at that location, not at Home Assistant's. A plane on several properties
with locations of their own takes the first.

## Shading and yield

![Shading](../images/en/property-shading.png)

"Shade and light" → "PV modules" → "Compute" sends rays from every module to the sun, for each place it
reaches over the year, and checks what stands in between: buildings, dormers, fences, walls,
other modules, the terrain, the horizon and trees, with leaves (May to October) and without. The
browser does the computing; depending on the scene and the device it takes from seconds to a few
minutes. The result is kept.

More rays go from every module over its half of the sky. They tell how much of the **sky's light**
(the diffuse light from all directions, about half of a year's light in central Europe) buildings,
trees, terrain and horizon take from the module. A tall building in front of a carport thus costs
yield on dull days too, not only when it hides the sun. When you change the scene, Sunflow says that it needs recalculating.

- **Colour the modules**: "Loss over the year" colours each module by the share of direct light
  it loses over the year, from light yellow (0 %) to violet (from 40 %); "Shade at the moment" shows the shade on the chosen day at the chosen
  time.
- **Table of the PV arrays**: per array its kWp, the estimated yield of a year, the mean loss of
  direct light, the module shaded most and under "Sky" the mean loss of the sky's light; below, the sums for what is installed and what is planned. The name
  includes the forecast plane; where two arrays still read the same, they are numbered.
- **Strings: yield and loss from shade**: per string its kWp and yearly yield, also when it spans
  several arrays, and what the shade costs electrically. In series the weakest
  group of cells slows all others down until its bypass diode bridges it; modules with an
  optimizer are free of that. The columns show the loss by the light alone, as the string is
  wired, without optimizers and with an optimizer on every module. That tells whether optimizers
  pay off. Which module carries an optimizer is set at the PV array under **Optimizers**: per module
  one of its forecast plane's devices, "planned" for one still to be installed, or none; "On all
  modules" sets them all at once. With **modules of different types** in one string (for example old and new ones after an
  extension) it still carries one current: modules that could carry more are held back, weaker ones
  are passed by through their bypass diode when that brings more. The table names this loss at the
  string; it holds in any light and is part of the yield. Reckoned with each module's "Current at
  the working point (Impp)" from its data sheet; unset, Sunflow guesses it from power and size.
- **Map per PV array**: the share of shade by the sun's height and direction from the scene, and
  beside it what Sunflow learned for the same forecast plane from the measurements. If the strong
  cells are in the same places, the scene fits; otherwise something casting shade is missing or
  stands elsewhere.

The **yield of a year** is an estimate: the yield per kWp of an optimally placed array at the
place, converted to the direction and tilt of each array, less what shade costs its strings. A
bifacial PV fence counts its rear side and the light the ground throws back, by the cover around
each array (about 6 m around): sand and gravel more than lawn, asphalt less. Bifacial modules on
racks count their rear side at 60 % (the rows shade the ground below them). What the scene keeps from
the rear side (the sun from behind and its half of the sky) is taken off; the table names it as
"rear side … % shaded". You enter the
starting value under "Location (GPS)" (from a yield map or your installer), fetch it from PVGIS,
or Sunflow takes a rough value by the latitude.

Below the table the **yield per month** shows as bars (planned arrays lighter on top): the light on
each array month by month with its shade, weighed by the months' weather, from PVGIS where fetched,
else typical for central Europe (the German weather service's monthly means of 1991 to 2020). In December
almost three quarters of the light there come scattered from the whole sky, in summer just under half: flat
roofs and those facing north therefore give more in winter than the sun's path suggests, and shade costs
less then. That cool modules give more power counts too. At first all strings count. A click on a string, at the
chart or in the table of strings, leaves it out; another click counts it again, "All" takes them all in again. A string with present and planned modules has two buttons,
"· present" and "· planned": each counts only its part, so the planned modules can be shown alone too. Arrays without a string are named after their array. Pointing at a month (or tapping it) shows its value.
The switch "per kWp" shows each array as a line of its own instead, divided by its power: so you see
which tilt and direction gives more in which month (steep modules in winter, say). A click on an array hides
or shows it; below the chart are the values of the month pointed at.

**Self-use and savings** are reckoned against your consumption measured over the last year: an
average day per month, hour by hour. A battery takes the surplus up to 90 % of its size; its size
can be changed to try other batteries. Shown are the share used yourself, feed-in, import,
self-sufficiency and the savings a year with the mean import price and the feed-in rate of your
configuration. With the cost of the planned arrays (or, without planned ones, of the whole plant)
Sunflow tells after how many years they pay back. It needs measurements from every month of the
last year. For the **battery** Sunflow tells up to which size each further kWh still saves at least
25 € a year (about 400 € per kWh over 15 years); for every **inverter** with an AC power what other
sizes would cut off and from which size it stays under 1 %.

The estimate takes two more losses off and names them below the table:

- **Clipping**: an inverter object with its "Most AC power" cuts the PV arrays of its forecast
  planes there. Reckoned over a year of clear skies every ten minutes, with each module's shade,
  counted by the share of direct light. Beside it stands the ratio of kWp to kW, so an inverter
  can be checked before buying too.
- **Ageing**: a PV array with "Installed in the year" loses the "Ageing of the modules" (under
  "Location", usually 0.3 to 0.7 %) for each year since, or what its module states. Planned arrays are new.
- **Data sheet values**: "More from the data sheet" of a PV array holds the temperature coefficient (how much
  power warm modules lose), the operating temperature NOCT (how warm they get) and the ageing in the first
  and in each later year. A module from the device catalog brings what its data sheet states; "Take the values
  again" fetches it for a module chosen earlier. Empty fields are reckoned with usual values (-0.35 %/K,
  45 °C). The ageing on a data sheet is the guaranteed maximum; where it only states the power at the end of
  the warranty, Sunflow works it out from that.

### Accuracy

All yields, losses, savings and payback times on this page are **approximations from a simplified
model, not promised values**. They help to compare variants and to find gross mistakes; before
buying they replace neither a yield report nor the offer of a specialist company. The main
simplifications:

- Without PVGIS the yield per kWp is estimated from the latitude alone; with PVGIS it is still a
  mean of many years, single years differ from it (often by 5 to 10 %).
- The shade comes from the scene as you built it: heights, distances and trees are as exact as
  your entries. Direct light is reckoned under clear skies, the light from the sky (diffuse) with a
  usual share per month, as if it came equally strong from everywhere.
- Self-use and savings take an average day per month instead of real weather; on changeable days
  the real self-use is lower.
- Prices stay as they are today; maintenance, interest, taxes and a battery's ageing are left
  out. The battery suggestion reckons with about 400 € per kWh over 15 years.
- Inverter, cables and soiling are only in the starting value as a flat share; for the modules'
  temperature usual monthly values count, not the weather at your place.

### Climate data from PVGIS

For a better estimate Sunflow can ask the PVGIS service of the European Commission (Joint Research
Centre): the yield per kWp of each of your PV faces from many years of satellite data, and the
horizon from the terrain model.

This happens only if you allow it, and only on your click ("Allow and fetch climate data …" under
"Location (GPS)"). Sent are the property's location, rounded to about a kilometre, and the tilt
and direction of every PV face. You withdraw the permission there or under
[Settings → Display](settings.md#display). "Take the horizon from the climate data" enters the
horizon from PVGIS into the scene.

### Light on the windows

"Shade and light" → "Window" → "Compute" shows for every window of a building (roof windows and
dormers too) how much light it gets and what planned modules and awnings take from it:

- **Sun**: hours a day under a clear sky, averaged over the year, counted by the sunlit part of the glass.
- **Sky**: how much of the sky's light arrives. The same window would get 100 % with nothing in front of
  it.
- **Light**: the loss over the year to what is ticked above: "with the planned modules" (all PV arrays
  marked as planned, also on a fence) and "with the awning out". The column only shows where something
  is planned or there is an awning, and one of them is ticked. The awning counts from April to September only;
  in the winter half of the year it is taken for rolled in (in the southern hemisphere the other way round).

"covered" stands at windows with something right in front of them, a garage built onto the wall for
example. Windows behind a wing are not in the list. Roof windows and dormers are called by their side of
the roof. Names, colours and rooms can be changed afterwards without computing again.

A click on a window shows it month by month, as light of a usual year or as hours of sun, and tells the
difference between summer and winter. "Colour the windows" shows the light in the scene, dark for
little, yellow for much. It is worked out in the browser and not stored.

The numbers are for comparing, not a proof: light thrown back by neighbouring walls or the underside of
a canopy is not in them, nor what the glass itself takes.

### Light in the rooms

![Light in the rooms](../images/en/property-light.png)

"Shade and light" → "Rooms" shows how bright the house is inside and what planned modules change about it. It
needs [rooms drawn in the floor plan](#rooms-in-the-floor-plan); it works itself out, also after every change.

- **Two plans**, "so far" and "with modules", colour the rooms smoothly from dark through dim and bright to very
  bright; the marks in the legend show where a step ends. Point at a place to read its lux and its step. An evenly grey day without a lamp is meant, at the height of a table. The line shows how far it is very bright
  without the modules. A click enlarges a plan. With nothing planned there is only one.
- **"Comparison", "Overcast", "Sunny"**: "Comparison" always takes the same overcast day (10,000 lux outside) and is
  the one to compare rooms and plans by. "Overcast" and "Sunny" show the rooms in a **month and at a time of day**,
  "Now" sets both to this moment. "Sunny" shows the patch of sun at the height of a table, and adds the light that
  floor, walls and the ground outside throw back. The scene moves its sun along.
- **"with the awning out"** (only with an awning in the scene) holds for plans, list and calendars. Below it stands
  which rooms the awning takes how much light from. From October to March it counts as rolled in (in the southern
  hemisphere from April to September), except in "Comparison", which knows no month.
- **"Shutters"** (only where windows are ticked "with a shutter") sets how far they are open, all together. The closed
  part covers the glass from the top and holds for plans, list and calendars. Below it stands which rooms the shutters take
  how much light from. **"Shutters as now"** takes their position from Home Assistant once, for each
  [connected room](#connecting-rooms-with-home-assistant) the average of its shutters. Sunflow moves no shutter by this. Light through
  the slots and tilted slats do not count. What the planned modules take is still told for open shutters.
  The tick is in the floor plan at the chosen window, "All windows have shutters" sets it everywhere in the walls; for
  roof windows and dormers it is in the building's settings.
- **Open rooms, passages and glass doors** pass light on: rooms without a wall between them count as one for it, behind
  a glass door or a passage it is brightest at the door. Mostly that is less than expected: the room behind often
  stays in the same step, but the colours still show the difference.
- **Openings of stairs** connect the floors: what falls on the opening above brightens the room below, most of all right
  under it, and a bright room below gives a little upwards, too. Both floors have to be divided into rooms for it. The
  steps take about half.
- **Windows in a flat roof** brighten the room below, most of all right under them. Sunflow assumes a straight shaft
  with white walls through roof and ceiling.
- **In the attic** gable windows, roof windows and dormers count. A roof window brings much more light than a dormer of the
  same width, as it faces the sky. Only places at least 1 m high are worked out. The part of a roof window above a level
  ceiling does not count. Windows in the pitched roof of a house whose attic is not divided into rooms, and in the roof of
  a wing, light no room.
- **In the basement** it counts what the ground, the light well, steps and the cover leave of the light, and what the
  well's walls throw back. A well that is wider, wider at the top or painted white brings more light, and so
  does an open one instead of a grating. Even then a usual basement window leaves a room "dark"; it gets bright enough
  to live in with a courtyard or on a slope.
- **The list** names the rooms that lose most first. Basement rooms without a window come last and do not count as the
  darkest room.
- **An opened room** shows over the year when it is bright enough without a lamp (at least "bright", beside the patch
  of sun). A second calendar shows in which month and at which time the sun comes in, and when the modules
  take it away. A click on a place sets that time, "Look at it in the house" shows it in 3D. The property needs a
  location for this.
- **"Try out windows"** opens the floor plan with the tool "Window". "Back to the house" returns here, worked out
  anew.

PV arrays ticked as "planned" count as planned, and a carport or terrace roof when all modules on it are. If the
roof is built already, set "Already built" to "yes" in the carport's settings.

The figures are an **approximation**: furniture, curtains, and patches of sun through the openings of stairs are missing,
glass and the colours of the walls are assumed, as is the usual light outside; twilight and passing clouds do not
count. A room may really be one step brighter or darker, the difference
between the two plans is more reliable. To check, measure the illuminance on the table on an evenly grey day and
right after it outside under the open sky: inside divided by outside, in percent, is the daylight factor. Dark is
below 0.3%, dim up to 0.7%, bright up to 1.5%. It is no proof, to EN 17037 for example.

### Comparison with the measurements

What Sunflow learns from the measurements ([PV by sun position](user-interface.md#analysis)) knows
a position of the sun only once the sun stood there on a clear day: learned since autumn, it knows
nothing of the high summer sun. The scene knows what casts shade from every direction.

So Sunflow checks in shadow mode whether the scene can fill that gap: it keeps the lowest and the
highest positions of the sun out of the learning as a test and predicts them from the rest, once
with the plane's usual factor and once with the shading from the scene. Under Analysis → "PV by
sun position (test)" the tile **Property model for sun positions never measured** shows the error
per hour for both. Planning does not use it yet; the tile appears once the shading is computed,
the PV array is assigned to a forecast plane and there are enough clear hours.

## Editing with an assistant

An AI assistant can read the scene through the [MCP server](mcp.md#editing-the-property) and, if
you explicitly allow it there, change it: "put a garage beside the house", "add a second property
for the garden". Every change can be taken back.
