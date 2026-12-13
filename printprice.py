#!/usr/bin/env python3
"""
printprice - cost and price a 3D print, in rupees.

    printprice 120 4                  weight in grams, print time in hours
    printprice 120 4 -n "Pen stand"   name it
    printprice 120 4 -f 12            12 min a part on supports and sanding
    printprice 240 7 -q 2 -f 12       two on the plate: give the plate's totals
    printprice 120 4 --price 499      check a price you already have in mind
    printprice                        asks for weight and time

Shop rates live in ~/.config/printprice.json. Change one for a single run with
a flag, or make it permanent with --save:

    printprice --fil 950 --save       filament went up to 950/kg
    printprice --rates                show current rates
"""

import argparse
import json
import math
import os
import sys

CONFIG = os.path.join(
    os.environ.get("XDG_CONFIG_HOME", os.path.expanduser("~/.config")),
    "printprice.json",
)

DEFAULTS = {
    "fil": 800.0,      # filament, rupees per kg
    "fail": 15.0,      # % of prints scrapped
    "watts": 120.0,    # average draw while printing
    "tariff": 8.0,     # rupees per unit (kWh), top slab
    "consum": 20.0,    # nozzle, plate, glue - rupees per kg pushed
    "fund": 10.0,      # machine fund, rupees per print hour
    "pack": 0.0,       # packaging, rupees per unit
    "labour": 150.0,   # your hands-on time, rupees per hour
    "setup": 10.0,     # minutes a plate: slicing, plate prep, popping parts off
    "finish": 0.0,     # minutes a part: supports, sanding, assembly
    "mywork": 100.0,   # % of the hands-on time you do, not your friend
    "markup": 2.5,     # default multiplier on raw cost
    "share": 50.0,     # friend's cut, % of profit
    "round": 10.0,     # round worked-out prices up to the nearest this
}

RATE_KEYS = list(DEFAULTS)

LABELS = {
    "fil": "Filament",
    "fail": "Failure rate",
    "watts": "Printer draw",
    "tariff": "Electricity",
    "consum": "Consumables",
    "fund": "Machine fund",
    "pack": "Packaging",
    "labour": "Labour rate",
    "setup": "Setup time",
    "finish": "Finishing time",
    "mywork": "Work you do",
    "markup": "Markup",
    "share": "Friend's share",
    "round": "Round price up",
}

UNITS = {
    "fil": "rupees/kg",
    "fail": "%",
    "watts": "W average",
    "tariff": "rupees/unit",
    "consum": "rupees/kg",
    "fund": "rupees/hour",
    "pack": "rupees/unit",
    "labour": "rupees/hour",
    "setup": "minutes/plate",
    "finish": "minutes/part",
    "mywork": "% of labour",
    "markup": "x cost",
    "share": "% of profit",
    "round": "to nearest rupee step",
}


# ---------------------------------------------------------------- formatting

def inr(n, paise=False):
    """Rupees with Indian digit grouping."""
    neg = n < 0
    if paise:
        whole, frac = divmod(round(abs(n) * 100), 100)
        tail = ".%02d" % frac
    else:
        whole, tail = round(abs(n)), ""
    s = str(whole)
    if len(s) > 3:
        last3, rest = s[-3:], s[:-3]
        groups = []
        while len(rest) > 2:
            groups.insert(0, rest[-2:])
            rest = rest[:-2]
        if rest:
            groups.insert(0, rest)
        s = ",".join(groups) + "," + last3
    return ("-" if neg else "") + "₹" + s + tail


def bar(fraction, width=18):
    filled = int(round(max(0.0, min(1.0, fraction)) * width))
    return "█" * filled + "·" * (width - filled)


def rule(width=58):
    return "─" * width


# ------------------------------------------------------------------- config

def load_rates():
    rates = dict(DEFAULTS)
    try:
        with open(CONFIG) as fh:
            saved = json.load(fh)
        for k in RATE_KEYS:
            if k in saved:
                rates[k] = float(saved[k])
    except FileNotFoundError:
        pass
    except (ValueError, OSError) as exc:
        print("Could not read %s (%s); using defaults." % (CONFIG, exc),
              file=sys.stderr)
    return rates


def save_rates(rates):
    os.makedirs(os.path.dirname(CONFIG), exist_ok=True)
    with open(CONFIG, "w") as fh:
        json.dump({k: rates[k] for k in RATE_KEYS}, fh, indent=2)
        fh.write("\n")


def show_rates(rates):
    print("\nShop rates  —  %s\n" % CONFIG)
    for k in RATE_KEYS:
        print("  %-14s %10s  %s" % (LABELS[k], ("%g" % rates[k]), UNITS[k]))
    print()


# ---------------------------------------------------------------------- math

def cost_of(grams, hours, qty, r):
    """Every rupee the plate costs, split into named lines."""
    fail = min(max(r["fail"], 0.0), 59.0) / 100.0
    material = grams / 1000.0 * r["fil"]
    lines = [
        ("Filament", material, True,
         "%g g at %s/kg" % (grams, inr(r["fil"]))),
        ("Scrap allowance", material / (1 - fail) - material, True,
         "%g%% failure rate" % r["fail"]),
        ("Electricity", r["watts"] / 1000.0 * hours * r["tariff"], True,
         "%.2f units at %s" % (r["watts"] / 1000.0 * hours, inr(r["tariff"]))),
        ("Nozzle, plate, glue", grams / 1000.0 * r["consum"], True,
         "%s/kg pushed" % inr(r["consum"])),
        ("Machine fund", hours * r["fund"], True,
         "%g h at %s/h" % (hours, inr(r["fund"]))),
        ("Setup labour", r["setup"] / 60.0 * r["labour"], True,
         "%g min a plate at %s/h" % (r["setup"], inr(r["labour"]))),
        ("Finishing labour", r["finish"] * qty / 60.0 * r["labour"], False,
         "%g min a part — supports, sanding" % r["finish"]),
        ("Packaging", r["pack"] * qty, False,
         "box, wrap, tag"),
    ]
    return [l for l in lines if l[1] > 0.0005]


def nice_step(amount, max_step):
    """Rounding step that shrinks with the amount, so it never moves a price by
    more than ~10%: a flat 10 turned every multiplier on a 6-rupee part into
    the same 20. Steps run 1, 2, 5, 10, 20, 50 ... capped at max_step.
    Same as niceStep() in the web app."""
    if not max_step or max_step <= 0:
        return 0
    cap = min(max_step, abs(amount) / 10.0)
    best = min(1, max_step)
    k = 1
    while k <= cap:
        for m in (1, 2, 5):
            if m * k > cap:
                return best
            best = m * k
        k *= 10
    return best


def round_up(price, step):
    """Tidy a worked-out price up to the next step. A price you typed is left alone."""
    step = nice_step(price, step)
    if step and step > 0:
        return math.ceil(price / step) * step
    return price


def split_pay(pot, share_frac, step):
    """Round the friend's share to a handable number, remainder to you, so the
    two always add back to the real total. floor(x+.5) to match the web app,
    which uses Math.round rather than Python's banker's rounding."""
    theirs = pot * share_frac
    step = nice_step(pot, step)
    if step and step > 0:
        theirs = math.floor(theirs / step + 0.5) * step
    theirs = max(0.0, min(pot, theirs))
    return pot - theirs, theirs


def labour_of(qty, r):
    """Rupees of hands-on time on the plate."""
    return (r["setup"] + r["finish"] * qty) / 60.0 * r["labour"]


def slicer_value(grams, hours, r):
    """What to type in Bambu Studio's money/kg field, loaded version."""
    fail = min(max(r["fail"], 0.0), 59.0) / 100.0
    gph = grams / hours if hours > 0 else 0.0
    power_per_kg = (r["watts"] / gph * r["tariff"]) if gph > 0 else 0.0
    return r["fil"] / (1 - fail) + r["consum"] + power_per_kg, gph


# -------------------------------------------------------------------- report

def report(name, grams, hours, qty, r, fixed_price=None):
    lines = cost_of(grams, hours, qty, r)
    plate = sum(v for _, v, _, _ in lines)
    cost = plate / qty

    print()
    print("  %s  —  %g g, %g h%s" %
          (name, grams, hours, (", %d per plate" % qty) if qty > 1 else ""))
    print("  " + rule())

    for label, value, per_plate, why in lines:
        if per_plate and qty > 1:
            why += "  \u00f7 %d" % qty
        print("  %-20s %9s  %s  %s" %
              (label, inr(value / qty, paise=value / qty < 10),
               bar(value / plate if plate else 0),
               why))

    print("  " + rule())
    print("  %-20s %9s%s" % ("RAW COST", inr(cost),
                             ("   (plate: %s)" % inr(plate)) if qty > 1 else ""))
    print()

    share = min(max(r["share"], 0.0), 100.0) / 100.0
    print("  %-10s %9s %9s %9s %9s" %
          ("", "price", "profit", "you", "friend"))
    print("  " + rule(52))

    if fixed_price is not None:
        rows = [("your price", fixed_price)]
    else:
        steps = sorted({2.0, 2.5, 3.0, 3.5, round(r["markup"], 2)})
        rows = [("%.1fx" % m, round_up(cost * m, r["round"])) for m in steps]

    for label, price in rows:
        profit = price - cost
        mine, theirs = split_pay(profit, share, r["round"])
        mark = " ←" if (fixed_price is None
                        and abs(price - round_up(cost * r["markup"],
                                                 r["round"])) < 0.01) else ""
        print("  %-10s %9s %9s %9s %9s%s" %
              (label, inr(price), inr(profit), inr(mine), inr(theirs), mark))

    print()

    # sanity checks on the row you would actually sell at
    price = (fixed_price if fixed_price is not None
             else round_up(cost * r["markup"], r["round"]))
    profit = price - cost
    per_hour = (profit * qty / hours) if hours > 0 else 0.0
    margin = (profit / price * 100) if price > 0 else 0.0
    gph = grams / hours if hours > 0 else 0.0

    print("  At %s:  %.0f%% margin  ·  %s profit per print hour  ·  %.1f g/hr"
          % (inr(price), margin, inr(per_hour), gph))

    # labour is paid out of cost, before the profit split, to whoever did it
    labour_unit = labour_of(qty, r) / qty
    pot = profit + labour_unit          # everything the two of you share
    if pot > 0.005 and profit > 0:
        my_work = labour_unit * min(max(r["mywork"], 0.0), 100.0) / 100.0
        exact_mine = (profit - profit * share) + my_work
        my_pay, their_pay = split_pay(pot, (pot - exact_mine) / pot, r["round"])
        drift = my_pay - exact_mine
        print("  Take-home:  you %s  ·  friend %s" % (inr(my_pay), inr(their_pay)))
        print("              %s to share on each: %s profit%s"
              % (inr(pot), inr(profit),
                 (" + %s labour" % inr(labour_unit)) if labour_unit > 0.005 else ""))
        step = nice_step(pot, r["round"])
        if step > 0 and abs(drift) >= 0.5:
            print("              their share rounded to the nearest %s, so you %s %s"
                  % (inr(step),
                     "keep an extra" if drift > 0 else "hand over",
                     inr(abs(drift))))
        if labour_unit > 0.005:
            print("              %.0f min of hands-on time a part, paid at %s/h "
                  "before any split"
                  % (r["setup"] / qty + r["finish"], inr(r["labour"])))

    warn = None
    if profit <= 0:
        warn = "This price does not cover the cost."
    elif cost > 0 and price / cost < 2:
        warn = "Under 2x cost leaves nothing for a reprint when one fails."
    elif 0 < per_hour < 20:
        warn = "Under %s20 profit per print hour — the plate is tied up a long time." % "₹"
    if warn:
        print("  ! " + warn)

    loaded, gph = slicer_value(grams, hours, r)
    addon = (hours * r["fund"] + r["pack"] * qty) / qty
    print()
    print("  Slicer money/kg:  %s raw filament" % inr(r["fil"]))
    print("                    %s loaded (scrap + power + consumables at %.1f g/hr),"
          % (inr(loaded), gph))
    print("                    then add %s per unit for machine fund%s."
          % (inr(addon), " and packaging" if r["pack"] > 0 else ""))
    print()


# ---------------------------------------------------------------------- main

def ask(prompt, default=None):
    while True:
        raw = input(prompt).strip()
        if not raw and default is not None:
            return default
        try:
            value = float(raw)
            if value > 0:
                return value
        except ValueError:
            pass
        print("  Give me a number greater than zero.")


def main():
    rates = load_rates()

    p = argparse.ArgumentParser(
        prog="printprice",
        description="Cost and price a 3D print, in rupees.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="Rates are stored in %s" % CONFIG,
    )
    p.add_argument("grams", nargs="?", type=float, help="filament used, grams")
    p.add_argument("hours", nargs="?", type=float, help="print time, hours")
    p.add_argument("-n", "--name", default="This print", help="product name")
    p.add_argument("-q", "--qty", type=int, default=1,
                   help="parts on the plate; give the PLATE's grams and hours, "
                        "cost comes back per part")
    p.add_argument("-f", "--finish", type=float, dest="finish",
                   help="minutes a part on supports, sanding, assembly")
    p.add_argument("--price", type=float,
                   help="check a price instead of listing markups")
    for k in RATE_KEYS:
        if k == "finish":
            continue  # already added above, with its -f short form
        # argparse %-formats help strings, so any literal % must be doubled
        p.add_argument("--" + k, type=float,
                       help=("%s (%s), now %g"
                             % (LABELS[k], UNITS[k], rates[k])).replace("%", "%%"))
    p.add_argument("--save", action="store_true",
                   help="write the rate flags given here back to the config")
    p.add_argument("--rates", action="store_true",
                   help="show current rates and exit")

    a = p.parse_args()

    for k in RATE_KEYS:
        v = getattr(a, k)
        if v is not None:
            rates[k] = v

    if a.save:
        save_rates(rates)
        print("Saved to %s" % CONFIG)
        if a.grams is None:
            show_rates(rates)
            return

    if a.rates:
        show_rates(rates)
        return

    grams, hours = a.grams, a.hours
    if grams is None or hours is None:
        print("\n  Read these off the slicer's estimate.")
        try:
            if grams is None:
                grams = ask("  Filament used (g): ")
            if hours is None:
                hours = ask("  Print time (h):    ")
        except (EOFError, KeyboardInterrupt):
            print()
            return

    if grams <= 0 or hours <= 0:
        p.error("weight and print time must both be greater than zero")

    report(a.name, grams, hours, max(1, a.qty), rates, a.price)


if __name__ == "__main__":
    main()
