// Rebuilds data/manifest.json from evidence on disk. A status is only "done" when its artefact exists and passed its check.
import fs from 'node:fs';
import path from 'node:path';
const root = path.resolve(path.dirname(new URL(import.meta.url).pathname), '..');
const I = {
  BICYCLE: 'BMX Freestyle Bicycle|Cruiser Bicycle|Fixie Single-Speed Bicycle|Mountain Bicycle|Triathlon Road Bicycle',
  BOAT: 'Azimut Luxury Motor Yacht|Cabin Cruiser Boat|Rigid Inflatable Dinghy|Sunseeker Predator 62 Speedboat|Beneteau Oceanis Sailing Yacht|Formula 350 Sport Speedboat|Sea Ray Sundancer Cabin Cruiser|Yamaha WaveRunner Jet Ski',
  BUS: 'Ford E-Series Shuttle Bus|Gillig Phantom Transit Bus|New Flyer Xcelsior Transit Bus|Setra S 431 DT Coach|Thomas Saf-T-Liner School Bus',
  CAR: 'Aston Martin DB5|Aston Martin Vanquish|Audi TT Coupe|BMW 5 Series E34|BMW 5 Series|BMW 7 Series|BMW M6 Coupe|Bugatti Veyron 16.4 Super Sport|Cadillac DTS Sedan|Chevrolet Bel Air 1955 Lowrider|Chevrolet Bel Air 1957|Chevrolet Camaro SS|Chevrolet Camaro Z28|Chevrolet Caprice Classic 1975|Chevrolet Cobalt SS|Chevrolet Corvette C3|Chevrolet Corvette C4|Chevrolet Impala 1959 Lowrider|Chevrolet Impala Sedan|Chevrolet Monte Carlo|Chrysler Turbine Car 1963|Dodge Charger|Dodge Charger SRT8|Dodge Viper SRT-10 Coupe|Dodge Viper SRT-10|Ferrari 458 Italia|Ferrari F50|Ford Crown Victoria|Ford Crown Victoria Sedan|Ford Crown Victoria Taxi|Ford Falcon Sedan|Ford Flex SUV Coupe|Ford Focus RS|Ford LTD Crown Victoria 1979|Ford Model A Hot Rod|Ford Mustang Boss 302 1970|Ford Mustang GT 2010|Ford Thunderbird 1955 Convertible|Holden Commodore|Honda Civic|Honda Civic Type R EK9|Hyundai Genesis Coupe|Infiniti G35 Coupe|Jaguar XJ Sedan|Koenigsegg CCX Supercar|Lamborghini Aventador LP 700-4|Lamborghini Gallardo|Lamborghini Murcielago LP640|Lexus LFA Supercar|Lexus LS Sedan|Lincoln Town Car Stretch Limousine|Maserati GranTurismo|Mazda MX-5 Miata NA|Mercedes-Benz S-Class|Mitsubishi Lancer Evolution X|Mitsubishi Lancer|Porsche 911 Carrera 997|Porsche 911 Carrera Cabriolet|Shelby GT500 Mustang|Tesla Roadster|Toyota Celica|Toyota Corolla AE86 Sedan|Toyota Prius Hybrid|Volkswagen Dune Buggy|Volkswagen Golf|Volkswagen Rail Buggy|Yamaha Raptor 700 Quad ATV',
  EMERGENCY: 'Bell 412 Police Helicopter|Ford Crown Victoria Police Interceptor|Ford Crown Victoria Police Interceptor (Older)|Ford E-Series Ambulance|Ford E-Series Police Van|Ford E-Series Prisoner Transport Van|Ford F-550 Riot Control Truck|Ford Taurus Police Sedan|Harley-Davidson Police Motorcycle|Lenco BearCat Armored Truck|Pierce Arrow XT Fire Truck',
  HELICOPTER: 'Bell 206 JetRanger Helicopter|Bell 412 Helicopter|Boeing AH-64 Apache Attack Helicopter|MD Helicopters MD 500|Sikorsky S-64 Skycrane|Sikorsky S-70 Black Hawk Helicopter',
  INDUSTRIAL: 'Concrete Mixer Truck|Construction Dump Truck|Caterpillar 773B Dump Truck|Caterpillar D9 Bulldozer|Club Car DS Golf Cart|Concrete Road Saw Cutter|Elgin Street Sweeper|Front-End Loader Truck|John Deere Ride-On Mower|Kalmar Container Handler|Kalmar Ottawa Terminal Tractor|Massey Ferguson Tractor|Toyota Forklift Truck|TUG 660 Aircraft Tug|Vintage Steam Traction Engine',
  MILITARY: 'AM General M998 Humvee|M1 Abrams Main Battle Tank',
  MOTORCYCLE: 'Custom Chopper Motorcycle|Ducati 1199 Panigale Sportbike|Ducati Monster Naked Bike|Ducati Panigale R Carbon Sportbike|Harley-Davidson Breakout Cruiser|Harley-Davidson Electra Glide Bagger|Honda CB750 Naked Bike|Honda CBR1000RR Sportbike|Honda CRF450X Dirt Bike|Yamaha VMAX 1200|Yamaha VMAX 1700|Yamaha YZF-R1 Sportbike',
  PICKUP: 'Chevrolet Caprice Wagon 1975|Ford F-100 Pickup 1972|Ford F-150 Pickup 2015|Ford F-150 Pickup|Ford F-150 SVT Raptor|Ford F-250 Super Duty Pickup|Jeep J10 Pickup|Rat Rod Pickup Truck',
  PLANE: 'Boeing 747-400 Jumbo Jet|Bombardier Challenger 600 Business Jet|Bombardier Learjet 60|Cessna 172 Skyhawk|Cessna 421 Golden Eagle|Extra 300L Stunt Plane|Grumman Ag Cat Crop Duster|Gulfstream G650 Business Jet|Lockheed C-130 Hercules|McDonnell Douglas F-18 Hornet|Motor Glider Aircraft',
  SUV: 'BMW X5|Cadillac Escalade|Chevrolet Suburban|Chevrolet Tahoe|Honda CR-V|Jeep Commander|Jeep Grand Cherokee SRT|Jeep Grand Cherokee WJ|Jeep Grand Cherokee XJ|Jeep Grand Wagoneer|Jeep Wrangler 2015|Jeep Wrangler JK|Land Rover Discovery|Land Rover Range Rover|Lexus LX 570|Mercedes-Benz GL-Class|Porsche Cayenne|Subaru Legacy Sedan|Suzuki Vitara|Toyota RAV4|Volvo V70 XC Wagon|Winnebago Journey Motorhome',
  TRUCK: 'Flatbed Utility Truck|Freightliner Box Truck|Freightliner Cascadia Semi Truck|Freightliner Semi Truck|Garbage Truck|International Box Truck|Isuzu NPR Box Truck|Ladder Fire Truck|Mitsubishi Fuso Box Truck|Oshkosh M939 Military Truck|Peterbilt 379 Semi Truck|Scrap Hauling Truck|Taco Food Truck|Tipper Dump Truck|Tow Truck|Utility Service Truck',
  VAN: 'Chevrolet Express Van|Ford Econoline Cargo Van|Ford Econoline Gang Van|Ford Econoline Passenger Van|Ford E-Series Box Van|Ford Transit Van|Full-Size Cargo Van|Renault Master Van|Step Van Box Van|Toyota Sienna Minivan|Volkswagen LT Van|Volkswagen Transporter Van|Volkswagen Type 2 Surf Van|Winnebago Motorhome',
};
// Inventory names that contradict the real vehicle. These need a ruling before research can start.
const CONFLICT = {
  'Jeep Grand Cherokee XJ': 'XJ is the chassis code of the Jeep Cherokee (1984-2001). The Grand Cherokee codes are ZJ, WJ and WK. Decide which vehicle is meant.',
  'Oshkosh M939 Military Truck': 'The M939 series was built by AM General and later BMY, not Oshkosh. Decide between the M939 and an Oshkosh model such as the MTVR.',
  'Ford LTD Crown Victoria 1979': 'The LTD Crown Victoria name started with model year 1980. The top 1979 trim was the LTD Landau. Decide which trim is meant.',
  'Toyota Corolla AE86 Sedan': 'The AE86 was sold as a two-door coupe and a three-door liftback, never as a four-door sedan. Decide on a body style.',
  'Ford Flex SUV Coupe': 'The production Flex was only built with five doors. Decide between the real car and a fictional coupe.',
};
const FILED = { 'Chevrolet Caprice Wagon 1975': 'Listed under PICKUP, but it is a station wagon. It will be modelled as the wagon.', 'Subaru Legacy Sedan': 'Listed under SUV, but it is a sedan. It will be modelled as the sedan.', 'Volvo V70 XC Wagon': 'Listed under SUV, but it is a raised estate car. It will be modelled as named.' };
const MULTI = new Set(['Aston Martin Vanquish', 'Audi TT Coupe', 'BMW 5 Series', 'BMW 7 Series', 'BMW M6 Coupe', 'Chevrolet Camaro SS', 'Chevrolet Camaro Z28', 'Chevrolet Impala Sedan', 'Chevrolet Monte Carlo', 'Dodge Charger', 'Dodge Charger SRT8', 'Ford Falcon Sedan', 'Ford Focus RS', 'Holden Commodore', 'Honda Civic', 'Jaguar XJ Sedan', 'Lexus LS Sedan', 'Mercedes-Benz S-Class', 'Mitsubishi Lancer', 'Porsche 911 Carrera Cabriolet', 'Shelby GT500 Mustang', 'Tesla Roadster', 'Toyota Celica', 'Toyota Prius Hybrid', 'Volkswagen Golf', 'Ford F-150 Pickup', 'Ford F-250 Super Duty Pickup', 'BMW X5', 'Cadillac Escalade', 'Chevrolet Suburban', 'Chevrolet Tahoe', 'Honda CR-V', 'Jeep Grand Wagoneer', 'Land Rover Discovery', 'Land Rover Range Rover', 'Mercedes-Benz GL-Class', 'Porsche Cayenne', 'Subaru Legacy Sedan', 'Suzuki Vitara', 'Toyota RAV4', 'Honda CBR1000RR Sportbike', 'Yamaha YZF-R1 Sportbike', 'Ducati Monster Naked Bike', 'Ford Transit Van', 'Renault Master Van', 'Toyota Sienna Minivan', 'Volkswagen Transporter Van', 'Massey Ferguson Tractor', 'Toyota Forklift Truck', 'Beneteau Oceanis Sailing Yacht', 'Azimut Luxury Motor Yacht', 'Sea Ray Sundancer Cabin Cruiser', 'Yamaha WaveRunner Jet Ski', 'Elgin Street Sweeper']);
const GENERIC = new Set(['Cabin Cruiser Boat', 'Rigid Inflatable Dinghy', 'Concrete Mixer Truck', 'Construction Dump Truck', 'Concrete Road Saw Cutter', 'Front-End Loader Truck', 'Vintage Steam Traction Engine', 'Custom Chopper Motorcycle', 'Rat Rod Pickup Truck', 'Motor Glider Aircraft', 'Flatbed Utility Truck', 'Garbage Truck', 'Ladder Fire Truck', 'Scrap Hauling Truck', 'Taco Food Truck', 'Tipper Dump Truck', 'Tow Truck', 'Utility Service Truck', 'Full-Size Cargo Van', 'Step Van Box Van', 'Winnebago Motorhome', 'Volkswagen Dune Buggy', 'Volkswagen Rail Buggy']);

const slugify = (s) => s.toLowerCase().replace(/[()]/g, '').replace(/[^a-z0-9]+/g, '_').replace(/^_|_$/g, '');
const json = (p) => (fs.existsSync(p) ? JSON.parse(fs.readFileSync(p, 'utf8')) : null);
const CHOICE = json(path.join(root, 'data/choices.json')) ?? {};
let n = 0;
const vehicles = [];
for (const [category, list] of Object.entries(I)) for (const name of list.split('|')) {
  const slug = slugify(name), dir = path.join(root, 'assets/vehicles', slug);
  const dossier = json(path.join(root, 'data/dossiers', `${slug}.json`)), build = json(path.join(dir, 'build.json')), qa = json(path.join(dir, 'qa.json'));
  const glb = [0, 1, 2].every((l) => fs.existsSync(path.join(dir, `lod${l}.glb`))), cabin = !['BICYCLE', 'MOTORCYCLE'].includes(category);
  const y = (ok) => (ok ? 'done' : 'not started'), valid = !!build && build.lods.every((l) => l.errors === 0), passed = !!qa && qa.pass && !!dossier?.visualReview;
  const status = { research: y(dossier?.sources?.length), references: dossier?.images ?? 0, modelling: y(glb), exterior: y(glb), interior: cabin ? 'not started' : 'not applicable', engine: category === 'BICYCLE' ? 'not applicable' : 'not started', material: y(glb && build.lods[0].materials > 1), rigging: y(glb), animation: y(glb && dossier?.rigTested), export: y(glb && valid), qa: passed ? 'done' : glb ? 'open' : 'not started' };
  const flag = CONFLICT[name] ? { kind: 'conflict', text: CONFLICT[name] } : FILED[name] ? { kind: 'note', text: FILED[name] } : MULTI.has(name) ? { kind: 'choose', text: 'Several generations or sizes carry this name. One has to be chosen before research starts.' } : GENERIC.has(name) ? { kind: 'choose', text: 'No make or model is given. A specific real vehicle has to be chosen as the reference.' } : null;
  vehicles.push({ n: ++n, category, name, slug, state: passed && valid ? 'complete' : glb ? 'review' : 'queued', reference: dossier?.reference ?? null, planned: dossier ? null : CHOICE[name] ?? null, flag: dossier ? null : flag, status });
}
if (n !== 202) throw new Error(`Inventory count is ${n}, expected 202`);
const done = vehicles.filter((v) => v.state === 'complete').length;
fs.mkdirSync(path.join(root, 'data'), { recursive: true });
fs.writeFileSync(path.join(root, 'data/manifest.json'), JSON.stringify({ total: n, complete: done, next: vehicles.find((v) => v.state !== 'complete')?.name ?? null, vehicles }, null, 1));
// per-vehicle reference folders
for (const v of vehicles) {
  const d = json(path.join(root, 'data/dossiers', `${v.slug}.json`)); if (!d) continue;
  const f = path.join(root, 'references', v.category.toLowerCase(), v.slug); fs.mkdirSync(f, { recursive: true });
  fs.writeFileSync(path.join(f, 'reference_sources.json'), JSON.stringify({ vehicle: v.name, reference: d.reference, sources: d.sources, unavailable: d.unavailable, assumptions: d.assumptions }, null, 1));
}
const unplanned = vehicles.filter((v) => (v.flag?.kind === 'choose' || v.flag?.kind === 'conflict') && !v.planned).map((v) => v.name); if (unplanned.length) console.log('no proposal yet:', unplanned.join(', '));
const unknown = Object.keys(CHOICE).filter((k) => !vehicles.some((v) => v.name === k)); if (unknown.length) console.log('choices.json names not in the inventory:', unknown.join(', '));
console.log(`manifest: ${done}/${n} complete, next: ${vehicles.find((v) => v.state !== 'complete')?.name}; conflicts ${Object.keys(CONFLICT).length}, need a choice ${vehicles.filter((v) => v.flag?.kind === 'choose').length}`);
