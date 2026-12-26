# What the browser and accessibility checks found

This is a scripted audit, run by an AI agent on 2026-12-25 on one Mac. No person using
VoiceOver, NVDA or any other screen reader took part, and no real phone was used.
Scripts find missing names, lost focus and broken layouts. They cannot tell you
whether a page makes sense to someone who only hears it.

## How it was run

Playwright 1.66.1 drove WebKit, Firefox and Chromium, outside the repository. It
is not a dependency. Each surface was opened in each engine at four sizes, in dark
and in light: 216 runs. In every run a script used the page, not only opened it. It took the
agents to a plan and to a refusal, stepped the loop, filled the memory explorer
until it refused, played, paused and moved the recording, searched the palette,
switched themes and wording, filtered the evidence, played a video, and opened
every screen of the app.

- A computer is 1440 by 900 and a tablet 768 by 1024.
- The iPhone 15 and the Pixel 8 are Playwright's descriptions of those phones,
  with touch. Firefox has no phone mode, so there it is the size and touch only.
- axe-core checked every state it could reach: dark, light, Plain, Technical, and
  with each dialog open.

**Real Safari was not used for the scripted runs.** Safari on this Mac refuses remote
control until a setting is changed, and the setting was left alone. WebKit is the engine
inside it, not the same program.

**Real Safari was opened by hand afterwards.** Safari 27.2 on macOS 26.6 loaded the
[landing page](assets/app/safari-landing.jpg) and the [app's Home](assets/app/safari-home.jpg)
on 2026-12-26. Both drew as they do in Chrome. That is two pages looked at, with nothing
clicked. It is not a test of every page.

## Results

No request left the computer in any run, and no run ended with a failed step.
"Fixed" means it failed on the first run and passed on the last.

| Surface | WebKit | Firefox | Chromium | Computer | Tablet | Phones |
|---|---|---|---|---|---|---|
| Landing | Fixed | Pass | Pass | Pass | Fixed | Fixed |
| Demos | Pass | Pass | Pass | Pass | Fixed | Fixed |
| Trust | Pass | Pass | Pass | Pass | Fixed | Fixed |
| The app | Fixed | Fixed | Fixed | Pass | Fixed | Fixed |
| Course | Pass | Pass | Pass | Known issue | Known issue | Known issue |
| Reference | Pass | Pass | Pass | Known issue | Known issue | Known issue |
| Docs | Pass | Pass | Pass | Known issue | Known issue | Known issue |

The pictures in [verify](assets/shots/verify/) are newer than the results. They were taken
again later the same day, on onpar 1.9.1, after the logo and colours changed: 36 pages in
the same three engines and sizes, by the same script, and two of the macOS window. They show
how the pages look now. The figures below are from the first audit, and neither axe-core nor
the 216 runs has been repeated. At that time the pages still had a Plain and Technical switch.
There is no picture of the demos page.

### What axe-core counted

Each figure is elements at fault, added up over every state. Nothing was critical,
before or after.

| Surface | States | Serious, before | Serious, after | Moderate, before | Moderate, after |
|---|---|---|---|---|---|
| Landing | 24 | 16 | 0 | 16 | 0 |
| The app | 52 | 0 | 0 | 16 | 0 |
| Demos | 4 | 0 | 0 | 0 | 0 |
| Trust | 4 | 0 | 0 | 4 | 0 |
| Course map | 8 | 96 | 96 | 0 | 0 |
| A lesson | 12 | 0 | 0 | 0 | 0 |
| Reference | 4 | 124 | 124 | 8 | 8 |
| Docs, two pages | 8 | 108 | 108 | 0 | 0 |

## What was fixed

- **The app on a phone.** The goal box had no width, so nobody could type a goal.
  Several screens scrolled sideways. The model list is now a card for each model.
- **Text over a picture.** WebKit did not blur what lies behind the agents' panel,
  so the drawing showed through the words. The panel is now nearly opaque. axe-core
  does not see this fault. It was found by looking at the pictures.
- **Colours in older browsers.** The app takes every colour from `light-dark()`,
  which Safari before 17.5 lacks. A short script now supplies them.
- **Lost focus.** A button that led to another screen left the keyboard on a hidden
  one. Focus now moves to the new screen, to the plan, or back to the goal box.
- **Silence.** The landing page and the app now announce when the agents finish, and
  whether the answer was a plan or a refusal.
- **A wrong description.** The hero drawing went on describing one GPU after you had
  picked another machine.
- **Names.** Four buttons were all called "Why". Every table on the trust page was
  called "Table".
- **Tab stops.** Forty-five small machines were forty-five stops. They are now one,
  and the arrow keys move between them.
- **Motion.** The animated logo ignored the reduced motion setting. The landing page
  also has a Pause motion button, in its footer.
- **Touch.** Buttons and standalone links are at least 44 pixels high on a phone.
- **High contrast.** The pressed button and the current page looked like the rest.
- **Narrow windows.** The demos and trust pages scrolled sideways at 320 pixels.
- **Video.** Each transcript is on the demos page, under its video.
- **No JavaScript.** The landing page had an empty space, an empty terminal and no menu
  on a phone. It now shows the drawing, the video and the menu.
- **Theme.** The app now follows the computer's setting until you change it.

## What else was measured

- **Keyboard.** Every stop on the landing, demos, trust and app pages was in view,
  uncovered and marked. Dialogs, in all three engines, took focus, kept it for 40
  presses of Tab, closed on Escape and gave it back.
- **Reduced motion.** Nothing moved and nothing played by itself.
- **Zoom.** At 200% and at 320 pixels wide, nothing needed sideways scrolling.
- **Speed.** This is an emulated Pixel 8 with the processor slowed four times. The
  longest task on the landing page was 142 ms, as it loads, and no other page
  passed 63 ms. The layout moved by 0.005 at most. In one of four runs, scrolling the
  landing page stalled for many seconds. It did not happen again and its cause is
  not known.

## The macOS window

`onpar desktop` built the window from this source and it was opened on an M4 Max.
It showed the page, ran the four agents, and started a 30 B model that was already
on the disk. Asked to end, it stopped the server and the model within a second. It
drew dark on a dark system. Light was checked by telling that one process to be
light, not by changing the system. The list macOS gives a screen reader was read
through as text, not heard, and named every control.

## What is still wrong

- **Course.** The names of the twelve lessons on the map do not match the words
  drawn there, which breaks voice control. It opens dark on a light system.
- **Reference.** Links inside a sentence differ from it by colour alone. Wide
  blocks of code cannot be scrolled from the keyboard.
- **Docs.** Inline code in dark has a contrast of 4.18, and 4.5 is needed. The
  boxes in the diagrams have names that do not match their words.

## What nobody has checked

- A person using a screen reader, voice control or a switch.
- Real Safari beyond the two pages above. A real iPhone, a real Android phone.
- Windows and Linux.
- Whether the captions and transcripts are enough for someone who cannot see the
  videos.
