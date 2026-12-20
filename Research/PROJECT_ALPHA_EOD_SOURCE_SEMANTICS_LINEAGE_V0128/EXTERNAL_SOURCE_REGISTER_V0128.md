# External source register — v0.1.2.8

| Subject | Source | Evidence note | Tier |
|---|---|---|---|
| MOEX ISS candles | https://www.moex.com/a8531 | Official ISS interface description; candle and historical data availability | Primary MOEX documentation |
| Split-adjusted OHLC / native volume semantics | https://pypi.org/project/moexapi/1.7.27/ | Independent implementation notes that ISS candle OHLC may be split-adjusted while candle volume remains in original units; corroborative, not official | Third-party technical documentation |
| Changeover schema | https://www.moex.com/s842 | `action_date`, `old_secid`, `new_secid`; changes of security IDs | Primary MOEX documentation |
| IRAO-003D–006D merger | https://www.moex.com/n2563 | Trading cessation from 2013-02-08 due issue consolidation / individual codes cancelled | Primary MOEX notice |
| IRAO-007D–008D merger | https://www.moex.com/n2826 | Trading cessation from 2013-03-21 due issue consolidation / individual codes cancelled | Primary MOEX notice |
| IRAO-003D–008D issue ISINs | https://reportcollection.inion.ru/reports/download/?reportId=3003#page=122 | 2012 annual report listing issue-specific ISINs | Issuer annual report copy |
| IRAO issue consolidation | https://reportcollection.inion.ru/reports/download/?reportId=3003#page=121 | Describes 2013 issue consolidation into the principal issue | Issuer annual report copy |
| MGNT-006D merger | https://www.moex.com/n585?nt=104 | MOEX says 006D ordinary issue ceased from 2012-04-23 due consolidation and code cancellation | Primary MOEX notice |
| MGNT-005D cancellation | https://www.magnit.com/en/media/press-releases/ojsc_magnit_announces_the_exclusion_of_its_securities_from_the_list_of_securities_admitted_to_tradin_14469/ | Issuer confirms individual code 005D annulled and trading stopped from 2010-04-21 | Primary issuer notice |
| Magnit issue documents | https://www.magnit.com/ru/disclosure/issue-documents/ | Official register of 004D, 005D, 006D issuer docs | Primary issuer page |
| Current MGNT | https://www.magnit.com/en/shareholders-and-investors/shares-and-gdrs/ | Current ordinary share ISIN | Primary issuer page |
| SBER-001D old issue | https://www.finmarket.ru/database/fintool/?id=26627 | Old common issue, reg 10201481B001D, ISIN RU0009029540 | Secondary registry |
| Current SBER | https://www.moex.com/ru/issue.aspx?board=tqbr&code=sber | Current common share, ISIN RU0009029540 | Primary MOEX instrument page |
| IRAO-001D old issue | https://www.moex.com/ru/stocks/irao-001d | Old common issue, reg 1-02-33498-E-001D, ISIN RU000A0JPNM1 | Primary MOEX instrument page |
| Current IRAO | https://www.moex.com/ru/stocks/irao | Current common share, ISIN RU000A0JPNM1 | Primary MOEX instrument page |
| VTBR-001D old issue | https://www.finmarket.ru/database/fintool/?id=27249 | Old common issue, reg 10401000B001D, ISIN RU000A0JP5V6 | Secondary registry |
| VTBR-002D old issue | https://preqveca.ru/placements/135/ | Old common issue, reg 10401000B002D, ISIN RU000A0JP5V6 | Secondary placement record |
| Current VTBR | https://www.moex.com/en/stocks/vtbr | Current common share, ISIN RU000A0JP5V6 | Primary MOEX instrument page |
| RU14TRNF1015 legacy | https://vsluh.ru/novosti/tek/privilegirovannye-aktsii-oao-ak-transneft-vklyucheny-v-kotirovochnyy-list-mmvb-pervogo-urovnya_7940/ | Preferred class; old issue count and nominal | Secondary historic listing report |
| Current TRNFP | https://www.moex.com/en/stocks/trnfp | Preferred share, ISIN RU0009091573, 155,487,500 shares, nominal RUB 0.01 | Primary MOEX instrument page |
| MAGN-002D old issue | https://finviewer.ru/mmk/shares/ | MMK additional issue reg 1-03-00078-A-002D; ISIN not recovered | Secondary issuer-capital timeline |
| Current MAGN | https://mfd.ru/marketdata/ticker/?id=716 | MAGN is MMK ordinary share, ISIN RU0009084396 | Secondary quote/instrument profile |
| MGNT-005D old issue ISIN | https://preqveca.ru/placements/5/ | Old issue reg 1-01-60525-P-005D, ISIN RU000A0JQGM3 | Secondary placement record |
| MGNT-004D temporary symbol | https://preqveca.ru/placements/memorandum/download/4/#page=53 | Historic prospectus indicates temporary MICEX code MGNT-004D and share ISIN | Prospectus copy |

All source URLs are included as evidence pointers. Where an old ISIN or primary issue notice was not recovered, the enrichment CSV leaves the field blank and keeps the link non-spliceable.


## Dataset-specific scale diagnostic

The all-symbol scan is calculated from the user-supplied D1 file itself; it is not an external source and is not presented as a general corporate-action master. The formula, broad threshold and interpretation limits are documented in `INDEPENDENT_SOURCE_SEMANTICS_AND_LINEAGE_QA_V0128.md`.
