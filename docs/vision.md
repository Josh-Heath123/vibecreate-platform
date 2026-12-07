# VibeCreate: vision

VibeCreate is a general-purpose, AI-assisted product engineering environment. A person
describes a product they want to make. VibeCreate turns that idea into a checked build
package: requirements, a system design, parametric CAD, purchased parts, wiring,
firmware and software, a bill of materials, and a step-by-step build and test guide.

It is not a CAD package, a PCB editor or a slicer. It orchestrates proven tools and
hands off clean files to them.

## Defining capabilities

1. Intent to measurable requirements, by asking the questions an engineer would ask.
2. Function-first system decomposition, with concept options compared and explained.
3. Manufacturable, parametric CAD (STEP for exchange, 3MF/STL for printing).
4. Correct electrical integration, checked by rules, drawn as a wiring diagram.
5. Working firmware and companion software, compiled and tested.
6. One bill of materials: print, buy, substitute, specialist fabrication; regional suppliers.
7. A guided build with assembly, wiring, flashing, calibration and test steps.
8. Connected change propagation: change one thing, see and approve every consequence.

## Principles

- General platform, concrete packs. The core knows nothing about any product category.
  Disciplines and processes are added as capability packs.
- AI proposes, code verifies, the user approves. Every AI change is a change set that
  passes schema and rule checks and is shown as a diff before it is applied.
- Honest boundaries. When a request is beyond what installed packs can design or verify,
  VibeCreate says so and marks what it could not check.
- Safety in code. Electrical and physical safety rules are implemented as validators,
  never only as prompt text. Mains-voltage work is blocked.
- Outputs, not demos. Success means someone builds a working product from the output.

## First users

Makers, robotics hobbyists, inventors and students with access to a 3D printer who can
follow instructions but cannot design mechanisms, electronics or firmware unaided.

## MVP envelope

Products made from FDM-printed parts (any printer, via user printer profiles), purchased
mechanical hardware, low-voltage electronics (24 V DC or less, USB or certified plug-in
supply) built from microcontroller boards, modules and through-hole parts, firmware in
C++ on PlatformIO, and an optional companion web app.

## Reference products (validation set)

- R1 Custom enclosure for an existing board with a display and buttons.
- R2 Environmental data logger with a display and a browser dashboard.
- R3 Two-axis pan-tilt mechanism controlled from a browser.
- R4 Motorised linear automation (for example a camera slider).

Generality test: R3 and R4 must be added with zero changes to `core/`.

Full plan: https://claude.ai/artifact/V6ouJE6W3bx7towzFbkCgT
