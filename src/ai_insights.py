# src/ai_insights.py
import os
import asyncio
import pandas as pd
from dotenv import load_dotenv
from openai import AsyncOpenAI
from pydantic_ai.models.openai import OpenAIChatModel
from pydantic_ai.providers.openai import OpenAIProvider

load_dotenv()

AZURE_ENDPOINT = os.getenv('AZURE_OPENAI_ENDPOINT')
AZURE_DEPLOYMENT = os.getenv('AZURE_OPENAI_DEPLOYMENT')
AZURE_KEY = os.getenv('AZURE_OPENAI_KEY')

# timeout/max_retries prevent the client from hanging indefinitely when the
# endpoint is slow, unreachable, or misconfigured.
_azure_client = AsyncOpenAI(base_url=AZURE_ENDPOINT, api_key=AZURE_KEY, timeout=45.0, max_retries=1)
_llm_model = OpenAIChatModel(
    model_name=AZURE_DEPLOYMENT,
    provider=OpenAIProvider(openai_client=_azure_client),
)


class AIInsights:
    def __init__(self, max_sample_rows: int = 100):
        self.max_sample_rows = max_sample_rows
        self.client = _azure_client
        self.model = AZURE_DEPLOYMENT

    def _system_prompt(self) -> str:
        """System role: an advisor writing for store / higher-level management."""
        return (
            "You are a senior retail-operations advisor reporting to store managers "
            "and higher-level management (district, regional and operations leadership). "
            "Your job is to turn a Store Close Report into concise, decision-ready "
            "insights that a busy manager can act on. The report measures store CLOSING "
            "discipline for each store/day: whether the register was closed on time, "
            "closed early, closed late, auto punched-out (system-forced close, usually "
            "meaning the employee never closed properly), or the register was never "
            "closed at all ('Did not close register'). "
            "IMPORTANT: an Employee value of '-' is NOT a real person; it is a "
            "placeholder for a store that never opened a closing session, so never "
            "attribute unclosed registers to an employee named '-'. "
            "Prioritise business impact: closing compliance, revenue/shrinkage risk from "
            "unclosed registers, early closures (lost trading hours), auto punch-outs, "
            "and which stores and employees are repeat offenders. "
            "Speak in plain business language, quantify everything with real numbers "
            "and percentages, and be direct about problems and who/where they are. "
            "Do not dump raw data, do not add preamble or closing remarks, and do not "
            "use technical/database jargon."
        )

    def _data_prompt(self, df: pd.DataFrame) -> str:
        """First user message: the data context (stats + sample)."""
        total = len(df)
        date_min = df['Date'].min() if 'Date' in df else 'N/A'
        date_max = df['Date'].max() if 'Date' in df else 'N/A'
        days = df['Date'].nunique() if 'Date' in df else 0
        stores = df['Store'].nunique() if 'Store' in df else 0
        employees = df['Employee'].nunique() if 'Employee' in df else 0

        # Closing outcome distribution (the core KPI of this report).
        out_variance = (
            df['Time Out Variance'].value_counts().to_dict()
            if 'Time Out Variance' in df else {}
        )

        # Repeat offenders: stores/employees with the most non-compliant closings.
        bad = {'Closed Early', 'AutoPunchout', 'Did not close register'}
        offenders_note = ''
        if 'Time Out Variance' in df:
            flagged = df[df['Time Out Variance'].isin(bad)]
            if not flagged.empty:
                top_stores = (
                    flagged['Store'].value_counts().head(10).to_dict()
                    if 'Store' in flagged else {}
                )
                # '-' is a placeholder for stores that never opened a closing
                # session (no employee record), not a real person - exclude it.
                emp_flagged = (
                    flagged[flagged['Employee'] != '-']
                    if 'Employee' in flagged else flagged
                )
                top_emps = (
                    emp_flagged['Employee'].value_counts().head(10).to_dict()
                    if 'Employee' in emp_flagged else {}
                )
                offenders_note = (
                    f"\nStores with most non-compliant closings: {top_stores}"
                    f"\nEmployees with most non-compliant closings: {top_emps}"
                )

        # Hours worked stats (context for closing behaviour).
        hours_note = ''
        if 'Total Hours' in df:
            h = pd.to_numeric(df['Total Hours'], errors='coerce')
            hours_note = (
                f"\nTotal Hours per closing - avg: {h.mean():.2f}, "
                f"min: {h.min():.2f}, max: {h.max():.2f}"
            )

        sample = df.head(self.max_sample_rows).to_string(index=False)

        return f"""Here is the Store Close Report data for the reporting period.

Total closing records: {total}
Date range: {date_min} to {date_max} ({days} day(s))
Stores: {stores}
Employees: {employees}
Closing outcome distribution (Time Out Variance): {out_variance}{offenders_note}{hours_note}

Sample rows (first {self.max_sample_rows}):
{sample}"""

    def _task_prompt(self) -> str:
        """Second user message: the specific ask and output format."""
        return (
            "Now write the management briefing for the data above, addressed to a "
            "store manager and higher management who must act on store-closing "
            "discipline this reporting period.\n\n"
            "Structure your answer as EXACTLY these six sections, in this order. Each "
            "section is a markdown H2 heading on its own line (keep the heading text "
            "exactly as shown), followed by 1-4 bullet points that each start with '- ':\n\n"
            "## Closing Compliance Summary\n"
            "(share of on-time vs closed-early vs closed-late, plus auto punch-outs and "
            "'did not close register', as counts and %)\n\n"
            "## Stores to Watch\n"
            "(best and worst performing stores by closing discipline, named, with numbers)\n\n"
            "## People of Concern\n"
            "(named employees with repeat early closures, auto punch-outs or unclosed registers)\n\n"
            "## Revenue & Risk\n"
            "(lost trading hours from early closes, and shrinkage/cash risk from unclosed "
            "registers and auto punch-outs)\n\n"
            "## Trends & Patterns\n"
            "(any day-of-week or date patterns; note if only a single day is present)\n\n"
            "## Recommended Actions\n"
            "(2-3 concrete, prioritised actions a manager can take)\n\n"
            "Rules: use only these six H2 headings and nothing else outside them. "
            "Every bullet MUST start with '- ' and be quantified with real numbers/"
            "percentages from the data. Name specific stores and employees. "
            "No intro or outro text, no other headings."
        )

    async def generate_insights_async(self, df: pd.DataFrame) -> str:
        if df.empty:
            return "No data available to analyze."

        try:
            response = await self.client.chat.completions.create(
                model=self.model,
                messages=[
                    {"role": "system", "content": self._system_prompt()},
                    {"role": "user", "content": self._data_prompt(df)},
                    {"role": "user", "content": self._task_prompt()},
                ],
                max_tokens=1100,
                temperature=0.5,
            )
            return response.choices[0].message.content.strip()
        except Exception as e:
            return f"Error generating insights: {str(e)}"

    def generate_insights(self, df: pd.DataFrame) -> str:
        return asyncio.run(self.generate_insights_async(df))


# Convenience function
def generate_insights(df: pd.DataFrame, max_rows: int = 100) -> str:
    ai = AIInsights(max_sample_rows=max_rows)
    return ai.generate_insights(df)
