# Forecasting and scenarios

Reference notes for Salma's concept answers. Each section is an original summary written for this
project from the source listed under it (accessed 2026-12-06). Lines marked "Salma setting" are
this project's own defaults, not claims from a source.

## The cash flow statement
A cash flow statement works like a bank statement for the business: it lists cash received (sales, loan money, interest) and cash paid out (inventory, payroll, rent, utilities, taxes, loan payments). Cash received minus cash paid out gives the cash position at the end of each month. Cash flow problems are a common reason small businesses fail, so reviewing this statement regularly matters as much as checking profit.
Source: SCORE, "12 Month Cash Flow Statement" template (https://www.score.org/resource/template/12-month-cash-flow-statement).

## Monthly projections
For a business plan, project the first year in monthly or quarterly detail and give a longer outlook (SBA suggests five years) at a coarser level. When estimating what it costs to start and run the business, cover at least a year of monthly expenses and keep one-time costs separate from recurring ones. Salma's forecast follows the same idea: start from this month's revenue and spending, apply the growth assumptions, add planned hires from the month they start, and add funding in the month the cash actually arrives.
Salma setting: Salma forecasts 24 months by default (configurable).
Source: U.S. SBA, "Write your business plan" (https://www.sba.gov/business-guide/plan-your-business/write-your-business-plan).

## Assumptions come first
A forecast is only as good as its assumptions, and the sales forecast is the one everything else depends on, so keep it realistic. Write every assumption down (growth per month, gross margin, spending growth, hiring dates, price changes) and explain them next to the numbers, so a reader can challenge them.
Sources: SCORE, "Break-Even Analysis" template (https://www.score.org/resource/template/break-even-analysis-template); U.S. SBA, "Write your business plan" (https://www.sba.gov/business-guide/plan-your-business/write-your-business-plan).

## Scenario analysis
Instead of a single forecast, build an optimistic, an expected and a pessimistic case, changing only a few drivers between them (usually revenue growth and spending) and stating exactly how they differ. Plan cash against the pessimistic case: a plan that only survives in the optimistic case is fragile. Scenarios also answer "what if" questions, such as the sales needed to cover a new hire or a loan.
Salma setting: the optimistic case uses 1.5x the expected revenue growth and 0.95x spending; the pessimistic case uses 0.5x growth and 1.10x spending. These multipliers are configurable defaults in config.py, not figures from the sources.
Source: SCORE, "Break-Even Analysis" template (https://www.score.org/resource/template/break-even-analysis-template).

## Actual versus forecast
Each month, compare what really happened with the forecast. Monthly burn is rarely constant, so track how revenue and spending are each moving rather than relying on one month. A large gap means an assumption was wrong: fix the assumption, not only the number.
Source: a16z, "16 Startup Metrics" (https://a16z.com/16-startup-metrics/).

## Funding requirement
Investors and lenders compare projected costs with projected revenue to judge a plan, and SBA advises explaining the projections and matching them to the funding request: how much, over what period, as debt or equity, and how the money will be used. Salma sizes a raise transparently: average monthly burn in the expected case x the runway the founder wants after raising, minus cash already in the bank, and never less than the deepest cash shortfall the forecast itself shows.
Salma setting: the target runway defaults to 18 months if the founder does not give one (configurable).
Source: U.S. SBA, "Write your business plan" (https://www.sba.gov/business-guide/plan-your-business/write-your-business-plan).
