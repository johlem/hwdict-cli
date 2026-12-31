"""EAN, UPC and GTIN barcodes: check digit and GS1 prefix. The product itself is not looked up."""
import re

from .model import Result

FORMATS = {8: "EAN-8 (GTIN-8)", 12: "UPC-A (GTIN-12)", 13: "EAN-13 (GTIN-13)", 14: "GTIN-14"}
IN_STORE, COMPANY = "restricted: numbers used inside a region or a shop", "restricted: numbers used inside a company"
# Source: https://www.gs1.org/standards/id-keys/company-prefix (read on 2026-12-31).
PREFIXES = """
000-019 United States|030-039 United States|060-139 United States|300-379 France|380 Bulgaria|383 Slovenia
385 Croatia|387 Bosnia and Herzegovina|389 Montenegro|400-440 Germany|450-459 Japan|460-469 Russia
470 Kyrgyzstan|471 Chinese Taipei|474 Estonia|475 Latvia|476 Azerbaijan|477 Lithuania|478 Uzbekistan
479 Sri Lanka|480 Philippines|481 Belarus|482 Ukraine|483 Turkmenistan|484 Moldova|485 Armenia|486 Georgia
487 Kazakhstan|488 Tajikistan|489 Hong Kong, China|490-499 Japan|500-509 United Kingdom|520-521 Greece
528 Lebanon|529 Cyprus|530 Albania|531 North Macedonia|535 Malta|539 Ireland|540-549 Belgium and Luxembourg
560 Portugal|569 Iceland|570-579 Denmark|590 Poland|594 Romania|599 Hungary|600-601 South Africa|603 Ghana
604 Senegal|607 Oman|608 Bahrain|609 Mauritius|611 Morocco|613 Algeria|615 Nigeria|616 Kenya|617 Cameroon
618 Côte d'Ivoire|619 Tunisia|620 Tanzania|621 Syria|622 Egypt|624 Libya|625 Jordan|626 Iran|627 Kuwait
628 Saudi Arabia|629 United Arab Emirates|630 Qatar|631 Namibia|640-649 Finland|680-681 China|690-699 China
700-709 Norway|729 Israel|730-739 Sweden|740 Guatemala|741 El Salvador|742 Honduras|743 Nicaragua
744 Costa Rica|745 Panama|746 Dominican Republic|750 Mexico|754-755 Canada|759 Venezuela|760-769 Switzerland
770-771 Colombia|773 Uruguay|775 Peru|777 Bolivia|778-779 Argentina|780 Chile|784 Paraguay|786 Ecuador
789-790 Brazil|800-839 Italy|840-849 Spain|850 Cuba|858 Slovakia|859 Czechia|860 Serbia|865 Mongolia
867 North Korea|868-869 Türkiye|870-879 Netherlands|880-881 South Korea|883 Myanmar|884 Cambodia|885 Thailand
888 Singapore|890 India|893 Vietnam|896 Pakistan|899 Indonesia|900-919 Austria|930-939 Australia
940-949 New Zealand|955 Malaysia|958 Macau, China
"""
USES = ((20, 29, IN_STORE), (40, 49, COMPANY), (50, 59, "GS1 US, reserved for future use"), (200, 299, IN_STORE),
        (950, 950, "GS1 Global Office"), (951, 951, "GS1 Global Office, General Manager Numbers"),
        (952, 952, "GS1 demonstrations and examples"), (960, 969, "GS1 Global Office, GTIN-8 numbers"),
        (977, 977, "serial publication (ISSN)"), (978, 979, "book (ISBN)"), (980, 980, "refund receipt"),
        (981, 983, "coupon"), (990, 999, "coupon"))


def _members():
    table = {}
    for entry in PREFIXES.strip().replace("\n", "|").split("|"):
        span, country = entry.split(" ", 1)
        low, _, high = span.partition("-")
        for number in range(int(low), int(high or low) + 1):
            table[number] = country
    return table


MEMBERS = _members()


def parse(text):
    digits = re.sub(r"[ -]", "", text)
    if re.fullmatch(r"[0-9]+(?:[ -][0-9]+)*", text) and len(digits) in FORMATS:
        return digits
    return None


def check_digit(body):
    """Weights 3, 1, 3, 1... from the right; the check digit completes the next ten."""
    total = sum(int(d) * (3 if i % 2 == 0 else 1) for i, d in enumerate(reversed(body)))
    return (10 - total % 10) % 10


def lookup(text, digits):
    result = Result(text, "ean", digits, "decoded", "", source="GS1 prefix list, built in",
                    source_date="2026-12-31", confidence="high")
    expected = check_digit(digits[:-1])
    result.fields = {"format": FORMATS[len(digits)], "check_digit": f"{digits[-1]} (correct)"}
    if int(digits[-1]) != expected:
        result.status, result.confidence, result.source, result.source_date = "invalid", "high", "check digit", ""
        result.summary = f"Wrong check digit: {digits[-1]} read, {expected} expected"
        result.fields["check_digit"] = f"{digits[-1]} (wrong, {expected} expected)"
        result.notes.append("At least one digit is misread or mistyped.")
        return result
    if len(digits) == 14:
        result.fields["packaging_level"] = digits[0]
    prefix = digits[:3] if len(digits) == 8 else digits.zfill(14)[1:4]
    number = int(prefix)
    result.fields["gs1_prefix"] = prefix
    if len(digits) == 8 and number < 100:
        use = IN_STORE
        result.notes.append("It could also be a UPC-E code, the short form of a UPC-A.")
    else:
        use = next((label for low, high, label in USES if low <= number <= high), None)
    if use == "book (ISBN)" and digits.zfill(13).startswith("9790"):
        use = "printed music (ISMN)"
    if use:
        result.fields["use"] = use
        result.summary = f"Valid {FORMATS[len(digits)].split(' ')[0]}, {use}"
    elif number in MEMBERS:
        result.fields["issued_by"] = f"GS1 {MEMBERS[number]}"
        result.summary = f"Valid {FORMATS[len(digits)].split(' ')[0]}, number issued by GS1 {MEMBERS[number]}"
        result.notes.append("The prefix is not the country of manufacture.")
    else:
        result.summary = f"Valid {FORMATS[len(digits)].split(' ')[0]}, prefix {prefix} not assigned in the list"
        result.confidence = "medium"
    result.notes.append("The product itself was not looked up: that needs an online database.")
    return result
