# PROJECT ALPHA

Algorithmic Trading and Quantitative Research System
for the Moscow Exchange (MOEX).

## V0136

[QUIK diagnostics and separate paper portfolios with SBMM](Python/alpha_paper/README_V0136.md) (RU)

## V0135

[Virtual trading setup, risk controls and offline replay](Python/alpha_paper/README.md) (RU)

## Technology Stack

- Python
- QUIK / QLua
- MOEX ISS / AlgoPack
- NumPy / Pandas
- PowerShell
- Git / GitHub

## Project Objectives

- Dynamic MOEX equity universe
- Market data collection and validation
- Technical indicators and signal research
- News and corporate actions analysis
- Portfolio construction
- Risk management
- Backtesting and walk-forward validation
- Paper trading
- Controlled live execution

## Repository Structure

| Directory | Purpose |
|---|---|
| Python | Core trading engine |
| Quik | QUIK and QLua integration |
| Research | Quantitative research and validation |
| Diagnostics | System diagnostics |
| Tests | Automated tests |
| Archive | Historical source versions |
| TradingRobotData | Local data, excluded from Git |

## Development Principles

- No look-ahead bias
- No survivorship bias
- Transaction cost modelling
- Out-of-sample validation
- Reproducible research
- Risk-first execution
- Paper trading before live deployment

## Security

API tokens and credentials must be stored locally.
Never commit passwords, broker credentials or API secrets.

Historical market data, generated research results,
local backups and binary archives are excluded from Git.

## Project Status

Active research and development.

Not approved for live trading.

## License

Proprietary software. All rights reserved.

### Daily portfolio research

[Run the V0134 daily portfolio lab](Research/PROJECT_ALPHA_DAILY_PORTFOLIO_V0134/README.md)
on the local V0131 CSV or separate public archives. Includes turnover costs,
annual walk-forward selection and market data diagnostics. Research only.
