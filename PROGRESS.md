# Progress

Work on the 27 vehicles that were `queued` at commit `cd0975e`. `data/manifest.json` holds the live state; this file says where to resume.

Complete 8, in review 3, not started 16.

## Complete

- Aston Martin DB5 (`aston_martin_db5`): 1964 Aston Martin DB5 saloon, right-hand drive, 4.0 litre triple-SU engine, Silver Birch
- Aston Martin Vanquish (`aston_martin_vanquish`): Aston Martin V12 Vanquish, first generation (2001-2007), right-hand drive, 5.9 litre V12
- Bugatti Veyron 16.4 Super Sport (`bugatti_veyron_16_4_super_sport`): 2010 Bugatti Veyron 16.4 Super Sport, black carbon with aluminium side line
- Chevrolet Camaro Z28 (`chevrolet_camaro_z28`): 1969 Chevrolet Camaro Z/28 sport coupe, 302 V8, four-speed, Daytona Yellow with black stripes
- Chevrolet Corvette C3 (`chevrolet_corvette_c3`): 1969 Chevrolet Corvette Stingray sport coupe, 350 V8, four-speed, Riverside Gold
- Dodge Charger (`dodge_charger`): 1969 Dodge Charger R/T, 440 Magnum, TorqueFlite, black with black vinyl roof and white tail stripe
- Ferrari 458 Italia (`ferrari_458_italia`): 2009 Ferrari 458 Italia, left-hand drive, Rosso Corsa, five-spoke forged wheels
- Ford Mustang Boss 302 1970 (`ford_mustang_boss_302_1970`): 1970 Ford Mustang Boss 302 SportsRoof, Grabber Blue, with sport slats, aerofoil and front spoiler

## In review

- Lamborghini Aventador LP 700-4 (`lamborghini_aventador_lp_700_4`): all measured checks pass and the scissor doors work, but the visual review failed: the wing tops above the front arches are crumpled, orange body skin shows inside the cabin beside the seats, and the nose is rounder than on the real car. Fix the front `BODY` stations and widen `hatch` in `pipeline/vehicles/car/lamborghini_aventador_lp_700_4.py`, re-export, then review again
- Porsche 911 Carrera 997 (`porsche_911_carrera_997`): all measured checks pass, but the roofline is wrong for a 911: it steps down to a flat tail behind the rear window, where the real car falls in one line. Lower the rear stations of the top three `BODY` lines and carry `CABIN` further back in `pipeline/vehicles/car/porsche_911_carrera_997.py`, re-export and review. The engine bay and open panels were not rendered in the viewer
- Ford Crown Victoria Police Interceptor (`ford_crown_victoria_police_interceptor`): the measured length is 5446 mm against the published 5385 mm (61 mm over, tolerance 15 mm), so `verify.mjs` fails; every other dimension passes. Find which `body` or `bumper` part overhangs in `pipeline/vehicles/emergency/ford_crown_victoria_police_interceptor.py` (the two `bumper_strip` sweeps are the first suspect), re-export and review the renders

## Not started, in manifest order

16. Ford E-Series Ambulance
17. Pierce Arrow XT Fire Truck
18. Bell 206 JetRanger Helicopter
19. Bell 412 Helicopter
20. Harley-Davidson Breakout Cruiser
21. Honda CRF450X Dirt Bike
22. Ford F-100 Pickup 1972
23. Ford F-150 SVT Raptor
24. Boeing 747-400 Jumbo Jet
25. Cessna 172 Skyhawk
26. Jeep Wrangler JK
27. Land Rover Range Rover (L322 (2002-2012))
28. Garbage Truck (Mack LR refuse truck)
29. Peterbilt 379 Semi Truck
30. Ford Transit Van (Fourth generation (2013 on))
31. Volkswagen Type 2 Surf Van

The two boats that were already in `review` (Sunseeker Predator 62, Beneteau Oceanis 40.1) were outside this task and are unchanged.

## Resume here

Next vehicle: **Ford E-Series Ambulance**. It can use the road controller (`rig.type = 'road'`) as it stands; add `EMERGENCY` to `FAMILY` in `pipeline/pack.mjs` first.

1. On a new machine run `pipeline/setup.sh`.
2. Copy the structure of `pipeline/vehicles/car/dodge_charger.py`, not its numbers. A body is a table of feature lines (`BODY`), a second table for the glasshouse (`CABIN`), then outlines cut into panels with `Skin.side`, `Skin.sym`, `Skin.one`.
3. `python3 <file> over prev` renders the photo overlay and six previews to `.work/`; `export` bakes and writes the raw GLB.
4. `node pipeline/pack.mjs <slug>`, `node pipeline/verify.mjs <slug>`, `npm run build`, `node pipeline/shoot.mjs <slug> out.jpg hero right ...`.
5. Put the review in `visualReview` in the dossier. Without it `manifest.mjs` keeps the vehicle in `review`.

## Known gaps that apply to every car

- No factory drawings or licensed true side views were used for most cars. Section heights come from three-quarter photographs, so expect 20 to 30 mm of uncertainty off the published overall figures.
- Cabins, engines and undersides follow written specifications and general layout. Most have no licensed reference photograph; each dossier says which.
- Undersides are open between the floor and the bumpers.
- Reference photographs are linked and credited in the dossiers. None were committed.
- The roof skin and body skin intersect without a blend. Close up, a fine saw-tooth line shows behind the rear window on several cars, most clearly on the 458 and Aventador.
- Glasshouse seams, shut lines and lamps were checked at 560 x 370 px per view, so small faults may remain.

## Pipeline changes made on the way

- `pack.mjs`: a `CAR` LOD budget.
- `verify.mjs`: extra checks for road vehicles (pivots exist, body mesh unique, engine and interior part counts). Existing checks and tolerances are unchanged.
- `marine.py`: `add(d='keep')` accepts surfaces that are already wound correctly.
- `kernel.py`: panel surfaces, camera-solve overlay, wheels, lamps, seats, wipers and dials.
