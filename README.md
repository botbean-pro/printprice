# printprice

Works out what a 3D print actually costs me, what to sell it for, and how the
profit splits. Rupees throughout.

Two versions of the same maths:

- **`printprice.py`** — command line. Python 3, standard library only.
- **`index.html`** — the same thing in a browser, with saved prints.
  Live at <https://botbean-pro.github.io/printprice/>

## The web version

Saved prints sit in a rail down the left, like a chat list. Click one to price
it; `+ New print` starts another. Without an invite link everything stays in that
browser's local storage. There's a backup box inside Shop rates that copies the
lot as text.

**Sync.** Two people can share one list. Each has a private invite link
(`…/printprice/#join=CODE`); opening it on any device signs that device in, asks
for a name the first time, and adds whatever prints were already saved there.
Prints and rates then match within about five seconds, and each person sees the
split from their own side, with the other's name on it. Edits made offline are
sent later. If both change the same print, the changes are merged field by field;
if both change the same field, the last one to sync wins.

**Plate layouts.** Each print holds as many layouts as you want: one part on the
plate, four, however many fit. Each row takes that plate's *total* grams and
hours, and the table divides it out per part. The layout earning the most per
hour of printer time is tagged `best`, which is the number that actually decides
what to run, since a full plate shares one heat-up and one setup between all the
parts on it.

**Sell at** belongs to the layout, not the print, so a one-off and a full plate
can carry different prices — sell singles at ₹549 and plate-of-four units at
₹449 if that's the deal. It takes either a multiplier or a flat price, and the
toggle converts between them, so switching from `2.5×` to a fixed price starts
you at whatever that multiplier came to. Prices worked out from a multiplier
round up to a tidy number: ₹10 steps from ₹100 up, smaller below that (₹5
around ₹90, ₹1 under ₹20) so rounding never moves a price by more than about
10%. A price you type is used exactly as typed. Every
layout's price shows in the table so you can compare them at a glance.

**Shop rates are behind a password**, so someone browsing the page can read the
rates but not change them. That is a lid, not a lock: it is a static site, the
check runs in the browser, and anyone who opens devtools can get past it. It
exists to stop accidental edits, nothing more.

### The sync server

`server/` is one Vercel function (project `printprice-sync`) in front of an
Upstash Redis store. The page itself still comes from GitHub Pages. Deploy with
`vercel deploy --prod` from inside `server/`. To replace a leaked link, change
`SYNC_CODE_A` or `SYNC_CODE_B` in the Vercel project and redeploy. The codes are
never in this repo.

## Using it

```
./printprice.py 120 4 -f 12 -n "Hogwarts pen stand"
```

Weight in grams and print time in hours, both read off the slicer's estimate.
`-f` is minutes a part spent pulling supports and sanding.

```
  Hogwarts pen stand  —  120 g, 4 h
  ──────────────────────────────────────────────────────────
  Filament                   ₹96  ████████··········  120 g at ₹800/kg
  Scrap allowance            ₹17  █·················  15% failure rate
  Electricity              ₹3.84  ··················  0.48 units at ₹8
  Nozzle, plate, glue      ₹2.40  ··················  ₹20/kg pushed
  Machine fund               ₹40  ███···············  4 h at ₹10/h
  Setup labour               ₹25  ██················  10 min a plate at ₹150/h
  Finishing labour           ₹30  ███···············  12 min a part — supports, sanding
  ──────────────────────────────────────────────────────────
  RAW COST                  ₹214

                 price    profit       you    friend
  ────────────────────────────────────────────────────
  2.0x            ₹428      ₹214      ₹107      ₹107
  2.5x            ₹535      ₹321      ₹161      ₹161 ←
  3.0x            ₹643      ₹428      ₹214      ₹214
  3.5x            ₹750      ₹535      ₹268      ₹268
```

### Flags worth knowing

| | |
|---|---|
| `-f 12` | minutes a part on supports, sanding, assembly |
| `-q 2` | two parts on the plate — give the **plate's** grams and hours, cost comes back per part |
| `--price 499` | check a price you've already decided instead of listing markups |
| `--mywork 50` | your friend does half the finishing, so half the labour money is theirs |
| `--rates` | show the stored rates |
| `--fil 950 --save` | filament went up; remember it |

Run it with no arguments and it asks for weight and time.

## The maths

```
raw cost = filament ÷ (1 − failure rate)
         + electricity + consumables
         + machine fund
         + labour
         + packaging

price    = raw cost × markup
profit   = price − raw cost
```

Three things this gets right that a per-gram number doesn't:

**Failure goes in as a divisor, not a multiplier.** If 15% of prints fail, the
survivors have to carry them, so material is `cost ÷ 0.85`, not `cost × 1.15`.

**Machine time is a real cost.** A four-hour print ties up the printer for four
hours whether it weighs 20 g or 200 g. The machine fund (₹/print hour) builds up
money for the nozzle, the belts, the plate and eventually the next printer.

**The payout is rounded so you can actually hand it over.** Your friend's share
goes to the nearest tidy step (₹10 on a big pot, down to ₹1 on a small one)
and you take the remainder, so the two always add back
to the real total rather than each being rounded and drifting apart.

**The raw cost goes back first, prep time included.** Filament, power, printer
wear and the hands-on time come out of the price before anything is split, and go
to the first person, who owns the printer and does the work. Only what's left is
profit to divide, so the web page's take-home figures are profit alone. If the
second person does some of the hands-on work (`mywork` under 100), that part of
the labour money is theirs. The page also shows the actual cash each person ends
up with. (The CLI still counts labour inside each person's figure; the cash is
the same.)

## Rates

The CLI stores these in `~/.config/printprice.json`, created on first `--save`.
The web version keeps its own copy, shared between both people when sync is on;
the CLI does not sync.

| key | meaning | default |
|---|---|---|
| `fil` | filament, ₹/kg | 800 |
| `fail` | % of prints scrapped | 15 |
| `watts` | average draw while printing | 120 |
| `tariff` | electricity, ₹/unit | 8 |
| `consum` | nozzle, plate, glue — ₹/kg pushed | 20 |
| `fund` | machine fund, ₹/print hour | 10 |
| `labour` | hands-on time, ₹/hour | 150 |
| `setup` | minutes a plate — slicing, prep, popping parts off | 10 |
| `finish` | minutes a part — supports, sanding | 0 |
| `mywork` | % of the hands-on time I do | 100 |
| `pack` | packaging, ₹/unit | 0 |
| `markup` | default multiplier on cost | 2.5 |
| `share` | friend's cut, % of profit | 50 |
| `round` | largest step prices round up to (smaller on cheap parts) | 10 |

Check `watts` against a plug meter if you ever get one, and `tariff` against the
top slab on the electricity bill rather than the headline rate.

## Bambu Studio

The `Price` field under Filament settings is labelled **money/kg** — no currency
attached, it just multiplies grams. Put **800** there and the slicer reports
true filament cost; everything else belongs in this tool, because the slicer
only knows grams and can't see failures, wear or your time.

The tool also prints a *loaded* ₹/kg if you'd rather the slicer's own estimate
land near the real cost. It's only accurate at the throughput of the print it
was calculated from, so it's a convenience, not the honest number.
