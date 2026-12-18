"""Parent message drafts in English and Tamil. Drafted to the outbox; nothing is sent automatically."""
from __future__ import annotations

FEE_EN = {"TUITION": "tuition fee", "HOSTEL": "hostel fee"}
FEE_TA = {"TUITION": "கல்விக் கட்டணம்", "HOSTEL": "விடுதிக் கட்டணம்"}


def rs(x: float) -> str:
    return f"₹{x:,.0f}"


def fee_names(demand: dict | None) -> tuple[str, str]:
    head = (demand or {}).get("fee_head", "TUITION")
    term = (demand or {}).get("term", "")
    return f"{FEE_EN.get(head, 'fee')} ({term})", f"{FEE_TA.get(head, 'கட்டணம்')} ({term})"


def receipt(name, amount, demand, ref, balance=0.0):
    en_fee, ta_fee = fee_names(demand)
    en = f"Received {rs(amount)} for {name}, {en_fee}. Receipt no: {ref}."
    ta = f"{name} அவர்களின் {ta_fee} {rs(amount)} பெறப்பட்டது. ரசீது எண்: {ref}."
    if balance > 0:
        en += f" Balance due: {rs(balance)}."
        ta += f" செலுத்த வேண்டிய மீதித் தொகை: {rs(balance)}."
    return en, ta


def duplicate_adjusted(name, amount, next_term):
    en = (f"We received {rs(amount)} twice for {name}. The extra payment is credited to the next term "
          f"({next_term}). Reply REFUND if you want it back instead.")
    ta = (f"{name} அவர்களுக்கான {rs(amount)} இரண்டு முறை செலுத்தப்பட்டுள்ளது. கூடுதல் தொகை அடுத்த பருவக் "
          f"கட்டணத்தில் ({next_term}) வரவு வைக்கப்பட்டுள்ளது. பணம் திரும்ப வேண்டுமெனில் REFUND என்று பதில் அனுப்பவும்.")
    return en, ta


def refunded(name, amount, reason="paid twice"):
    en = (f"{rs(amount)} {reason} for {name} has been refunded to the original payment method. "
          "It can take 5 to 7 working days to reach your account.")
    ta = (f"{name} அவர்களுக்காகச் செலுத்தப்பட்ட கூடுதல் தொகை {rs(amount)} நீங்கள் பணம் செலுத்திய அதே முறைக்கே "
          "திருப்பி அனுப்பப்பட்டது. உங்கள் கணக்கில் சேர 5 முதல் 7 வேலை நாட்கள் ஆகலாம்.")
    return en, ta


def excess_adjusted(name, amount, excess):
    en = f"Received {rs(amount)} for {name}. The extra {rs(excess)} is credited to the next term."
    ta = (f"{name} அவர்களுக்காக {rs(amount)} பெறப்பட்டது. கூடுதலாகச் செலுத்திய {rs(excess)} அடுத்த பருவக் "
          "கட்டணத்தில் வரவு வைக்கப்பட்டுள்ளது.")
    return en, ta


def split_confirm(amount, parts):
    en_parts = " and ".join(f"{rs(p['amount'])} for {p['name']}" for p in parts)
    ta_parts = ", ".join(f"{p['name']} அவர்களுக்கு {rs(p['amount'])}" for p in parts)
    en = (f"We received {rs(amount)} from you. We plan to apply it as {en_parts}. "
          "Reply YES to confirm, or call the fee office.")
    ta = (f"உங்களிடமிருந்து {rs(amount)} பெறப்பட்டது. இதை {ta_parts} என வரவு வைக்க உள்ளோம். "
          "உறுதிப்படுத்த YES என்று பதில் அனுப்பவும் அல்லது கட்டண அலுவலகத்தை அழைக்கவும்.")
    return en, ta


def split_done(amount, parts):
    en_parts = " and ".join(f"{rs(p['amount'])} for {p['name']}" for p in parts)
    ta_parts = ", ".join(f"{p['name']} அவர்களுக்கு {rs(p['amount'])}" for p in parts)
    return (f"Your payment of {rs(amount)} is applied: {en_parts}. Receipts will follow.",
            f"நீங்கள் செலுத்திய {rs(amount)}: {ta_parts} என வரவு வைக்கப்பட்டது. ரசீதுகள் விரைவில் அனுப்பப்படும்.")
