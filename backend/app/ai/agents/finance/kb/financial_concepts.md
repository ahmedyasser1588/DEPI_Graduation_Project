# Financial concepts for early-stage startups

Reference notes for Salma's concept answers. Each section is an original summary written for this
project from the source listed under it (accessed 2026-12-06). Lines marked "Salma setting" are
this project's own defaults, not claims from a source. Formulas match engine.py.

## Revenue, COGS and gross profit
Revenue is what customers pay you. Cost of goods sold (COGS) covers the costs of making, delivering and supporting what you sold, so it grows with each sale. Gross profit = revenue - COGS, and gross margin = gross profit / revenue x 100. Companies draw the COGS line in different places, so a founder should be able to say exactly what is counted in and out of their gross profit figure.
Source: a16z, "16 Startup Metrics" (https://a16z.com/16-startup-metrics/).

## Fixed, variable and semi-variable costs
Fixed costs stay the same in a period whatever you sell: rent, salaries, insurance, software subscriptions. Variable costs rise and fall with each unit sold. Some costs are mixed (semi-variable), such as a phone plan with a base fee plus usage; split them into their fixed and variable parts where you can. Costs billed every quarter or year should be converted to a monthly amount before any monthly calculation.
Sources: U.S. SBA, "Break-even point" calculator page (https://www.sba.gov/breakevenpointcalculator); Carta, "Burn rate" (https://carta.com/learn/startups/metrics/burn-rate/).

## Burn rate
Gross burn is the total cash going out each month. Net burn = gross burn - monthly revenue (cash coming in). Investors look mainly at net burn, because that is how fast the bank balance actually falls. Monthly burn is rarely constant, so it is more reliable to average it over several months and to watch how revenue and spending are each growing.
Sources: a16z, "16 Startup Metrics" (https://a16z.com/16-startup-metrics/); Carta, "Burn rate" (https://carta.com/learn/startups/metrics/burn-rate/).

## Runway
Runway = cash in the bank / average monthly net burn: the number of months until the money runs out if nothing changes. It only applies while net burn is positive. Knowing it tells a founder when to start planning the next funding round. There is no universal "good" burn rate or runway; it depends on stage and plans.
Salma setting: Salma labels runway under 3 months as critical, 3-6 months as a warning and 6+ months as healthy. These bands are configurable defaults in config.py, not figures from the sources.
Sources: Carta, "Burn rate" (https://carta.com/learn/startups/metrics/burn-rate/); a16z, "16 Startup Metrics" (https://a16z.com/16-startup-metrics/).

## Break-even point
Break-even is the sales level where total revenue equals total costs: no profit and no loss. Break-even units = fixed costs / (price - variable cost per unit). Break-even revenue = fixed costs / contribution margin, where contribution margin = (price - variable cost per unit) / price. If price is not above variable cost, there is no break-even point. Sales above break-even produce profit; below it, a loss.
Source: U.S. SBA, "Break-even point" calculator page (https://www.sba.gov/breakevenpointcalculator).

## Using break-even well
Treat break-even as a planning estimate, not an exact accounting figure, and add roughly 10% to cover expenses you did not foresee. The basic formula assumes one product; with several products, work each one out separately or combine their monthly totals. Break-even also answers practical questions, such as how many extra sales it takes to pay for a new hire or a loan, and it can be split into weekly or daily sales targets. A common planning aim is to break even within about 6 to 18 months of launch; a longer path is a signal to revisit costs or pricing.
Sources: U.S. SBA, "Break-even point" calculator page (https://www.sba.gov/breakevenpointcalculator); SCORE, "Break-Even Analysis" template (https://www.score.org/resource/template/break-even-analysis-template).

## Customer acquisition cost (CAC)
CAC is the full cost of winning one customer: sales and marketing spend in a period divided by the new customers won in that period. Include every acquisition cost, such as referral fees, credits and discounts, or CAC will look better than it is. "Blended" CAC also counts customers who arrived for free; "paid" CAC counts only customers from paid channels and is the better test of whether paid growth can scale. Acquisition usually gets more expensive as you reach wider audiences.
Source: a16z, "16 Startup Metrics" (https://a16z.com/16-startup-metrics/).

## Lifetime value (LTV) and LTV:CAC
LTV estimates the profit a customer brings over the whole relationship. A common way to compute it: monthly contribution per customer x average customer lifetime, where lifetime = 1 / monthly churn. Strictly, contribution means revenue minus all variable costs of serving that customer. With only a few months of data, it is safer to report the value actually earned over 12 or 24 months than to predict a long lifetime. LTV:CAC compares what a customer is worth with what it cost to win them; investors often treat about 3x as a rough benchmark of healthy unit economics. CAC payback = CAC / monthly contribution per customer.
Salma setting: Salma uses ARPU x gross margin as monthly contribution, because founders rarely know their full variable cost per customer. If you know it, contribution margin is the more accurate input. Salma also flags ratios below 1 as unsustainable and above 5 as possibly under-investing in growth; these flags are its own defaults.
Sources: a16z, "16 Startup Metrics" (https://a16z.com/16-startup-metrics/); a16z, "Why Do Investors Care So Much About LTV:CAC?" (https://a16z.com/why-do-investors-care-so-much-about-ltvcac/).

## Churn
Customer churn for a month = customers lost / customers at the start of that month. Revenue churn uses monthly recurring revenue lost instead of customers. "Net" churn subtracts upsell revenue, which can hide how many customers are leaving, so look at gross churn too. Companies define churn differently, so always say which version a number uses.
Source: a16z, "16 Startup Metrics" (https://a16z.com/16-startup-metrics/).
