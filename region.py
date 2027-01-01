"""The country whose prices are shown: the one chosen in Settings, at first the one Windows is set to.

It's a country and not a currency, because every store decides by itself what someone pays where. In Turkey, Steam asks for US dollars and
GOG for lira. CheapShark only knows US prices, so the wishlist keeps those apart from the ones of the country (deals.py).
"""
import re

import datafiles

USUAL = "US"
# Every country with a code of its own (ISO 3166). Where a store has no prices of its own it uses those of a region, or US dollars.
COUNTRIES = """AD AE AF AG AI AL AM AO AQ AR AS AT AU AW AX AZ BA BB BD BE BF BG BH BI BJ BL BM BN BO BQ BR BS BT BV BW BY BZ CA CC CD CF CG CH CI CK CL
CM CN CO CR CU CV CW CX CY CZ DE DJ DK DM DO DZ EC EE EG EH ER ES ET FI FJ FK FM FO FR GA GB GD GE GF GG GH GI GL GM GN GP GQ GR GS GT GU GW GY HK HM HN
HR HT HU ID IE IL IM IN IO IQ IR IS IT JE JM JO JP KE KG KH KI KM KN KP KR KW KY KZ LA LB LC LI LK LR LS LT LU LV LY MA MC MD ME MF MG MH MK ML MM MN MO
MP MQ MR MS MT MU MV MW MX MY MZ NA NC NE NF NG NI NL NO NP NR NU NZ OM PA PE PF PG PH PK PL PM PN PR PS PT PW PY QA RE RO RS RU RW SA SB SC SD SE SG SH
SI SJ SK SL SM SN SO SR SS ST SV SX SY SZ TC TD TF TG TH TJ TK TL TM TN TO TR TT TV TW TZ UA UG UM US UY UZ VA VC VE VG VI VN VU WF WS YE YT ZA ZM ZW""".split()

# The currency each store took where on 2026-12-31, for saying so before anything is asked online. Nothing is worked out with it: every price
# comes with its own. Anywhere else it's US dollars. "" is where Steam sells nothing.
CURRENCIES = {
    "steam": {"EUR": "AD AL AT AX BA BE BG CY CZ DE DK EE ES FI FO FR GF GI GP GR HR HU IE IT LT LU LV MC ME MK MQ MT NC NL PF PT RE RO RS SE SI SJ SK SM VA",
              "GBP": "GB GG GS IM JE", "CHF": "CH LI", "AED": "AE", "AUD": "AU", "BRL": "BR", "CAD": "CA", "CLP": "CL", "CNY": "CN", "COP": "CO", "CRC": "CR", "HKD": "HK", "IDR": "ID",
              "ILS": "IL", "INR": "IN", "JPY": "JP", "KRW": "KR", "KWD": "KW", "KZT": "KZ", "MXN": "MX", "MYR": "MY", "NOK": "NO", "NZD": "NZ", "PEN": "PE", "PHP": "PH", "PLN": "PL",
              "QAR": "QA", "RUB": "RU", "SAR": "SA", "SGD": "SG", "THB": "TH", "TWD": "TW", "UAH": "UA", "UYU": "UY", "VND": "VN", "ZAR": "ZA", "": "BL BQ CU CW IR KP MF SS SX"},
    "gog": {"EUR": "AD AT BE BG BL CY DE EE ES FI FR GF GP GR HR IE IS IT LT LU LV MC ME MF MQ MT NC NL PF PM PT RE RS SI SK SM VA WF YT",
            "GBP": "FK GB GG GI IM IO JE SH", "DKK": "DK FO GL", "CHF": "CH LI", "AUD": "AU NZ", "RUB": "BY RU", "AED": "AE", "BRL": "BR", "CAD": "CA", "CNY": "CN", "CZK": "CZ", "HUF": "HU",
            "IDR": "ID", "ILS": "IL", "JPY": "JP", "KRW": "KR", "KZT": "KZ", "MXN": "MX", "NOK": "NO", "PLN": "PL", "RON": "RO", "SAR": "SA", "SEK": "SE", "SGD": "SG", "THB": "TH",
            "TRY": "TR", "UAH": "UA", "ZAR": "ZA"}}

now = {"country": USUAL}


def country():
    return now["country"]


def tagged(price, usual, currency):
    """A price as it's kept: [now, usually] in US dollars, and with the currency's code behind it in any other."""
    return [price, usual] + ([] if currency == "USD" else [currency])


def is_price(value):
    return isinstance(value, list) and len(value) in (2, 3) and all(map(datafiles.is_number, value[:2])) and all(map(is_currency, value[2:]))


def is_currency(value):
    return isinstance(value, str) and re.fullmatch("[A-Z]{3}", value) is not None
