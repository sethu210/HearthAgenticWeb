# 40 · Partner sites

Status: **ready** (revised 2026-11-28: gateways on 127.0.0.1, Paws tools; content unchanged).

Every partner follows `20-booking-template.md` and/or `30-shop-template.md` plus `00-platform.md`.
This file fixes each site's identity, ports and content. All businesses, people and addresses are
fictional (PLT-DEMO).

## PTN-REG: Registry

| # | id | Name | Kind | Tier | Local gateway | Network | Front agent | Ref prefix | Phone (Ofcom drama) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | `dental` | Hullbridge Family Dental | booking (appointment) | mvp | `http://127.0.0.1:8101` | `hullbridge_family_dental` | `hullbridge_dental_assistant` | HFD | 01632 960101 |
| 2 | `larder` | Hullbridge Larder | shop | mvp | `http://127.0.0.1:8102` | `hullbridge_larder` | `hullbridge_larder_assistant` | HLA | 01632 960102 |
| 3 | `leisure` | Hullbridge Leisure | booking (session) | tier2 | `http://127.0.0.1:8103` | `hullbridge_leisure` | `hullbridge_leisure_assistant` | HLE | 01632 960103 |
| 4 | `outfitters` | Hullbridge Outfitters | shop (variants) | tier2 | `http://127.0.0.1:8104` | `hullbridge_outfitters` | `hullbridge_outfitters_assistant` | HOU | 01632 960104 |
| 5 | `paws` | Hullbridge Paws | booking (stay + appointment) + shop | tier2 | `http://127.0.0.1:8105` | `hullbridge_paws` | `hullbridge_paws_assistant` | HPA | 01632 960105 |
| 6 | `littlenest` | Little Nest Childcare | booking (session) | tier3 | `http://127.0.0.1:8106` | `little_nest_childcare` | `little_nest_assistant` | LNC | 01632 960106 |
| 7 | `motors` | Hullbridge Motors | booking (appointment) | tier3 | `http://127.0.0.1:8107` | `hullbridge_motors` | `hullbridge_motors_assistant` | HMO | 01632 960107 |
| 8 | `homeservices` | Hullbridge Home Services | booking (appointment) | tier3 | `http://127.0.0.1:8108` | `hullbridge_home_services` | `hullbridge_home_assistant` | HHS | 01632 960108 |
| 9 | `eyecare` | Hullbridge Eyecare | booking (appointment) | tier3 | `http://127.0.0.1:8109` | `hullbridge_eyecare` | `hullbridge_eyecare_assistant` | HEY | 01632 960109 |
| 10 | `cuts` | Hullbridge Cuts | booking (appointment) | tier3 | `http://127.0.0.1:8110` | `hullbridge_cuts` | `hullbridge_cuts_assistant` | HCU | 01632 960110 |
| 11 | `cottages` | Hullbridge Cottages | booking (stay) | tier3 | `http://127.0.0.1:8111` | `hullbridge_cottages` | `hullbridge_cottages_assistant` | HCO | 01632 960111 |

**PTN-REG-001** (MUST) `config/sites.json` matches this table exactly.
- OPEN: PLT-DEMO-004 name check for each business.

## PTN-1: Hullbridge Family Dental (`dental`)

- **Services** (child / adult price):
  - Check-up 20 min (£0 / £29.50)
  - Hygienist clean 30 min (— / £55.00)
  - Child fluoride varnish 10 min (£0 / —)
  - Emergency appointment 20 min (£25.00 / £45.00)
- **Resources:** Dr Priya Patel, Dr Tom Hughes, Hygienist Jess Moore (all fictional).
- **Hours:** Mon–Fri 08:30–17:30, Sat 09:00–12:00. Late evening on Thu to 19:00.
- **Cannot do:** orthodontics/braces, cosmetic whitening, home visits, NHS registration questions.
- OPEN: show NHS facts (e.g. free NHS dental care for under-18s) only if verified. Otherwise keep the prices fictional and add "Demo prices".
- Built (T-305, 2026-11-29): `partners/sites/dental/`.
  - Services: check-up and emergency with Dr Patel or Dr Hughes; hygienist clean and fluoride varnish with Jess Moore.
  - Closed on the bank holidays to Easter 2027 (25, 26, 28 Dec, 1 Jan, 26 and 29 Mar).
  - The `demoNote` says the prices are demo prices and real NHS charges differ. This stands until the NHS OPEN is resolved.
  - Theme primary `#0b5d6b` (white text 7.4:1).

## PTN-2: Hullbridge Larder (`larder`)

- About 60+ products (fruit and veg, bakery, dairy, pantry, meat and fish, frozen, household) covering vegetarian, vegan, gluten-free and dairy-free weekly dinners.
- **Delivery:** £3.50; free over £40; minimum £15; slots Mon–Sat 16:00–18:00 and 18:00–20:00, capacity 6.
- **Cannot do:** alcohol, prescriptions, cash on delivery, same-day orders after 12:00.
- Built (T-503): `partners/sites/larder/site.json` has 95 fictional products in 7 categories, checked by the allergen keyword test; avocados are low on stock (3) so the page and agent show "Only 3 left". Theme: `#2f5d1f` green.

## PTN-3: Hullbridge Leisure (`leisure`), Tier 2

- **Sessions:**
  - Swimming lessons, stages 1–5 (10-week courses, Sat mornings, capacity 8, £65.00 per course)
  - Junior football (Wed 17:00, £5.00 a session)
  - Holiday Club (Mon–Fri 08:30–16:30 on dates that match Hearth's seeded INSET and half-term days, ages 4–11, capacity 20, £32.00 a day)
  - Family swim (Sun, £9.00 per family)
- **Categories:** child (with an age bound per service), family.
- **Rule:** holiday club refuses ages outside 4–11. The age is provided as a number (not personal); the description says the site cannot check it and the agent must apply it.
- **Cannot do:** gym memberships, birthday party hire, private lessons.
- Built (T-701, 2026-11-29):
  - Swimming is five services, `swim_stage_1`..`swim_stage_5` (Sat 09:00 to 12:40, 40 minutes each, ages from 4–7 up to 11). Junior football is for ages 5–11 and capacity 16; family swim is Sun 14:00 and capacity 15.
  - The holiday club uses `session.onDates: "demo_school_closures"`. Its dates come from `common/demo_calendar.py`, which Hearth's seed also uses. They are relative to today, so after a few days reload the demo to keep the two in step.
  - The holiday club has `childcare: true`: when Hearth logs a confirmed booking, it also adds a childcare event that day, in the same Undo, so the briefing's holiday gap closes.
  - The booking window is 60 days, so half term is bookable. Closed dates are 25 Dec and 1 Jan only: a 26 Dec closure would have removed every Saturday course in December.

## PTN-4: Hullbridge Outfitters (`outfitters`), Tier 2

- School uniform (fictional Hullbridge Primary colours: polo, sweatshirt, trousers, skirt, PE kit), children's coats and shoes (UK child sizes 7–13, adult 1–6), age-sized clothing (2–3 to 12–13), gifts (toys, books, crafts).
- **Gift wrap:** £3.00.
- **Delivery:** £3.95, free over £50.
- **Cannot do:** school logo embroidery for other schools, returns via the assistant, adult clothing.
- Built (T-702): 47 products, 32 with sizes (ages 2-3 to 12-13; shoes UK 7–13 child and 1–6 adult). Some sizes are sold out, deterministically (e.g. the sweatshirt in age 7-8), so the agent shows substitutes. No minimum order. Delivery slots are Mon–Sat 10:00–14:00 and 14:00–18:00. Products carry no dietary tags or allergens, so the page hides those filters and the network's instructions talk about sizes instead (`engine.sells_food`).

## PTN-5: Hullbridge Paws (`paws`), Tier 2

- **Booking:**
  - Dog boarding (stay, per night £28.00, min 2 nights, any day changeover, 10 kennels)
  - Cat boarding (£18.00 a night)
  - Grooming (appointment, small £35.00 / large £50.00)
- **Shop:** about 20 pet products (own-brand food, treats, flea and worming treatments that are non-prescription only).
- **Cannot do:** vet treatment, prescription medicines, pet taxi.
- Built (T-703): template `partners/combined/` (network and routes).
  - One database holds both templates' state; the shop's holds table is `shop_holds`.
  - The shop pages are at `/shop` and `/shop/confirm`, and each half's page links to the other.
  - `GET /api/holds/{id}`, confirm and decline go to whichever template holds the id. A shop hold's status carries `confirmPath: "/shop/confirm"`, and Hearth's relay uses that path (only `/confirm` or `/<word>/confirm`) with the origin from config.
  - `POST /api/lookup` with `orderNo` is an order, with `ref` a booking.
  - Booking references are `HPA-1234`, order numbers `HPA-12345`.
  - Pet products carry no allergens (the UK 14 are for human food).
- **Note:** combines both templates. Its network has the union of the booking and shop tools (BKG-ACT, SHP-ACT). Names do not collide (`hold_slot` vs `hold_basket`). `site.json` has a `shop` section.

## PTN-6: Little Nest Childcare (`littlenest`), Tier 3

- **Sessions:** Backup day care (Mon–Fri 08:00–18:00, ages 1–11, capacity 6, £70.00 a day, bookable from 07:00 the same day); Holiday cover (same rates).
- **Rule:** age bound applied by the agent (as Leisure).
- **Cannot do:** overnight care, care for a sick child with a fever (it points to its sick-child policy text).
- Note: this states realistic policies, so a sick-day request yields an honest answer.

## PTN-7: Hullbridge Motors (`motors`), Tier 3

- **Services:** MOT (60 min, £54.85 shown as "Demo price"), Interim service (90 min, £129.00), Full service (180 min, £219.00). Courtesy car not available.
- **Cannot do:** bodywork, tyres to order, collection and delivery.

## PTN-8: Hullbridge Home Services (`homeservices`), Tier 3

- **Services:** Boiler service (60 min, £85.00), Gutter clear (120 min, £95.00), Chimney sweep (60 min, £70.00).
- **Time windows:** AM 08:00–12:00 / PM 12:00–17:00 (appointment slot = a window).
- **Cannot do:** emergency call-outs, gas-leak advice (it says to call the national gas emergency number shown on the page; VERIFY the number before showing it), new installations.

## PTN-9: Hullbridge Eyecare (`eyecare`), Tier 3

- **Services:** Eye test (child £0 / adult £25.00, 30 min), Contact lens check (adult £30.00).
- **Cannot do:** prescriptions by chat, frame selection, medical advice.

## PTN-10: Hullbridge Cuts (`cuts`), Tier 3

- **Services:** Child cut (£12.00, 20 min), Adult cut (£24.00, 30 min), Family bundle (£50.00, 90 min, up to 4 people).
- **Cannot do:** colouring consultations, home visits.

## PTN-11: Hullbridge Cottages (`cottages`), Tier 3

- **Units:** Riverside (sleeps 4), Saltmarsh (sleeps 6), Old Boathouse (sleeps 2). Fictional, near Hullbridge.
- **Rules:** min 3 nights; changeover Fri or Mon; pets allowed in Saltmarsh only (£20.00 a stay); prices vary by season (low/mid/high table in data).
- **Cannot do:** late check-out by chat, discounts, travel bookings.
- **Hearth link:** trips in Hearth can be booked here; pet boarding at Paws is suggested if pets aren't allowed.
