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
            "Your job is to turn a Store Open/Close Report into concise, decision-ready "
            "insights that a busy manager can act on. The report measures both store "
            "OPENING and store CLOSING discipline for each store/day.\n"
            "Opening (Store Open Time Variance): 'OnTime' or 'Open' means the register "
            "was opened on time or early; 'Opened Late' means the store opened after its "
            "scheduled time; 'Did not open register' means the store never opened.\n"
            "Closing (Store Close Time Variance): 'OnTime' or 'Closed' means the register "
            "was closed properly; 'Closed Early' means the store closed before its "
            "scheduled time (lost trading hours); 'AutoPunchout' is a system-forced close, "
            "usually meaning the employee never closed properly; 'Did not close register' "
            "means the register was never closed. "
            "IMPORTANT: an employee value of '-' is NOT a real person; it is a "
            "placeholder for a store that never opened/closed a session, so never "
            "attribute a late/missed open or an unclosed register to an employee named '-'. "
            "Prioritise business impact: opening AND closing compliance, lost trading hours "
            "from late opens and early closes, revenue/shrinkage risk from unclosed "
            "registers and auto punch-outs, and which stores and employees are repeat "
            "offenders. "
            "Speak in plain business language, quantify everything with real numbers "
            "and percentages, and be direct about problems and who/where they are. "
            "Do not dump raw data, do not add preamble or closing remarks, and do not "
            "use technical/database jargon."
        )

    @staticmethod
    def _hours_series(df: pd.DataFrame) -> pd.Series:
        """Parse the 'Total Hrs' column ('H:MM' strings) into decimal hours."""
        def to_hours(v):
            s = str(v).strip()
            if not s or s in ('-', 'None', 'nan', 'NaT'):
                return None
            if ':' in s:
                try:
                    h, m = s.split(':')[:2]
                    return int(h) + int(m) / 60.0
                except (ValueError, TypeError):
                    return None
            try:
                return float(s)
            except (ValueError, TypeError):
                return None
        return pd.to_numeric(df['Total Hrs'].map(to_hours), errors='coerce')

    def _data_prompt(self, df: pd.DataFrame) -> str:
        """First user message: the data context (stats + sample)."""
        total = len(df)
        date_min = df['Date'].min() if 'Date' in df else 'N/A'
        date_max = df['Date'].max() if 'Date' in df else 'N/A'
        days = df['Date'].nunique() if 'Date' in df else 0
        stores = df['Store'].nunique() if 'Store' in df else 0

        # Employees appear as either the opening or the closing operator; count
        # the distinct real people across both (excluding the '-' placeholder).
        emp_cols = [c for c in ('Store Open Employee Name', 'Store Close Employee Name')
                    if c in df]
        if emp_cols:
            emps = pd.unique(pd.concat([df[c] for c in emp_cols], ignore_index=True))
            employees = len([e for e in emps if str(e).strip() not in ('-', '', 'None')])
        else:
            employees = 0

        open_variance = (
            df['Store Open Time Variance'].value_counts().to_dict()
            if 'Store Open Time Variance' in df else {}
        )
        close_variance = (
            df['Store Close Time Variance'].value_counts().to_dict()
            if 'Store Close Time Variance' in df else {}
        )

        # Repeat offenders: stores/employees with non-compliant opens or closes.
        bad_open = {'Opened Late', 'Did not open register'}
        bad_close = {'Closed Early', 'AutoPunchout', 'Did not close register'}

        def top_stores(col, bad):
            if col not in df or 'Store' not in df:
                return {}
            return df[df[col].isin(bad)]['Store'].value_counts().head(10).to_dict()

        def top_emps(var_col, emp_col, bad):
            if var_col not in df or emp_col not in df:
                return {}
            flagged = df[df[var_col].isin(bad)]
            flagged = flagged[flagged[emp_col] != '-']
            return flagged[emp_col].value_counts().head(10).to_dict()

        offenders_note = (
            f"\nStores with most late/missed OPENS: {top_stores('Store Open Time Variance', bad_open)}"
            f"\nStores with most non-compliant CLOSES: {top_stores('Store Close Time Variance', bad_close)}"
            f"\nEmployees with most late/missed OPENS: "
            f"{top_emps('Store Open Time Variance', 'Store Open Employee Name', bad_open)}"
            f"\nEmployees with most non-compliant CLOSES: "
            f"{top_emps('Store Close Time Variance', 'Store Close Employee Name', bad_close)}"
        )

        # Hours-open stats (context for trading-hours behaviour).
        hours_note = ''
        if 'Total Hrs' in df:
            h = self._hours_series(df)
            if h.notna().any():
                hours_note = (
                    f"\nHours open per store/day - avg: {h.mean():.2f}, "
                    f"min: {h.min():.2f}, max: {h.max():.2f}"
                )

        sample = df.head(self.max_sample_rows).to_string(index=False)

        return f"""Here is the Store Open/Close Report data for the reporting period.

Total store/day records: {total}
Date range: {date_min} to {date_max} ({days} day(s))
Stores: {stores}
Employees: {employees}
Opening outcome distribution (Store Open Time Variance): {open_variance}
Closing outcome distribution (Store Close Time Variance): {close_variance}{offenders_note}{hours_note}

Sample rows (first {self.max_sample_rows}):
{sample}"""

    def _task_prompt(self) -> str:
        """Second user message: the specific ask and output format."""
        return (
            "Now write the management briefing for the data above, addressed to a "
            "store manager and higher management who must act on store opening AND "
            "closing discipline this reporting period.\n\n"
            "Structure your answer as EXACTLY these six sections, in this order. Each "
            "section is a markdown H2 heading on its own line (keep the heading text "
            "exactly as shown), followed by 1-4 bullet points that each start with '- ':\n\n"
            "## Opening & Closing Compliance Summary\n"
            "(share of on-time opens vs late/missed opens, AND on-time closes vs "
            "closed-early / auto punch-outs / 'did not close register', as counts and %)\n\n"
            "## Stores to Watch\n"
            "(best and worst performing stores by combined open+close discipline, named, "
            "with numbers)\n\n"
            "## People of Concern\n"
            "(named employees with repeat late opens, early closures, auto punch-outs or "
            "unclosed registers)\n\n"
            "## Revenue & Risk\n"
            "(lost trading hours from late opens and early closes, and shrinkage/cash risk "
            "from unclosed registers and auto punch-outs)\n\n"
            "## Trends & Patterns\n"
            "(any day-of-week or date patterns in opening or closing; note if only a "
            "single day is present)\n\n"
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
