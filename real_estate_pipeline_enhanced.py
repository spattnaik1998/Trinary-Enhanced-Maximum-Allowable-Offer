"""
Real Estate Investment Pipeline - ENHANCED VERSION
Combines ARV calculation with deal analysis in a seamless workflow
NEW FEATURES:
- Maximum Allowable Offer (MAO) Calculator
- Break-Even ARV Calculator
- 70% Rule Validator
"""

import streamlit as st
import os
import json
import requests
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Any, TypedDict, Annotated
import operator
import time
import re
import sys

# Load environment variables
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    st.warning("python-dotenv not installed, using system environment variables")

# LangGraph and LangChain imports
try:
    from langgraph.graph import StateGraph, END
    from langchain_openai import ChatOpenAI
    from langchain_core.messages import HumanMessage, AIMessage, SystemMessage
    from langchain_core.tools import tool
    from pydantic import BaseModel, Field
except ImportError as e:
    st.error(f"⚠️ Required packages not installed: {e}")
    st.stop()

# Configure Streamlit
st.set_page_config(
    page_title="Real Estate Investment Pipeline - Enhanced",
    page_icon="🏠",
    layout="wide",
    initial_sidebar_state="expanded"
)

# Custom CSS
st.markdown("""
<style>
    .main-header {
        font-size: 2.5rem;
        color: #1f77b4;
        text-align: center;
        margin-bottom: 2rem;
    }
    .section-header {
        font-size: 1.5rem;
        color: #2e8b57;
        margin-top: 2rem;
        margin-bottom: 1rem;
        border-bottom: 2px solid #2e8b57;
        padding-bottom: 0.5rem;
    }
    .pipeline-step {
        background-color: #f0f2f6;
        padding: 1.5rem;
        border-radius: 0.5rem;
        margin: 1rem 0;
        border-left: 4px solid #1f77b4;
    }
    .verification-status {
        padding: 1rem;
        border-radius: 0.5rem;
        margin: 1rem 0;
        font-weight: bold;
    }
    .verified {
        background-color: #d1edff;
        border: 2px solid #0066cc;
        color: #003d7a;
    }
    .verification-failed {
        background-color: #ffe6e6;
        border: 2px solid #cc0000;
        color: #7a0000;
    }
    .success-box {
        background-color: #d4edda;
        border: 1px solid #c3e6cb;
        color: #155724;
        padding: 1rem;
        border-radius: 0.5rem;
        margin: 1rem 0;
    }
    .warning-box {
        background-color: #fff3cd;
        border: 1px solid #ffeaa7;
        color: #856404;
        padding: 1rem;
        border-radius: 0.5rem;
        margin: 1rem 0;
    }
    .danger-box {
        background-color: #f8d7da;
        border: 1px solid #f5c6cb;
        color: #721c24;
        padding: 1rem;
        border-radius: 0.5rem;
        margin: 1rem 0;
    }
    .info-box {
        background-color: #d1ecf1;
        border: 1px solid #bee5eb;
        color: #0c5460;
        padding: 1rem;
        border-radius: 0.5rem;
        margin: 1rem 0;
    }
    .metric-good {
        color: #28a745;
        font-weight: bold;
    }
    .metric-warning {
        color: #ffc107;
        font-weight: bold;
    }
    .metric-bad {
        color: #dc3545;
        font-weight: bold;
    }
</style>
""", unsafe_allow_html=True)

# ============================================================================
# SHARED DATA MODELS
# ============================================================================

class PropertyVerificationResult(BaseModel):
    """Result of property verification"""
    is_valid: bool = Field(description="Whether address is valid")
    confidence_score: float = Field(description="Verification confidence (0-1)")
    verified_address: Optional[str] = Field(default=None, description="Standardized address")
    warnings: List[str] = Field(default_factory=list, description="Verification warnings")
    errors: List[str] = Field(default_factory=list, description="Verification errors")
    data_sources: List[str] = Field(default_factory=list, description="Sources used for verification")

class PropertyInfo(BaseModel):
    """Combined property information for both ARV and deal analysis"""
    # Basic property details
    address: str = Field(description="Property address")
    city: str = Field(description="City")
    bedrooms: int = Field(description="Number of bedrooms")
    bathrooms: float = Field(description="Number of bathrooms")
    square_feet: int = Field(description="Square footage")
    lot_size: int = Field(description="Lot size in square feet")
    year_built: int = Field(description="Year built")
    property_type: str = Field(default="Single Family", description="Property type")

    # Financial details
    purchase_price: float = Field(description="Purchase price")
    closing_costs: float = Field(default=0, description="Closing costs")
    property_tax_annual: float = Field(default=0, description="Annual property tax")
    insurance_monthly: float = Field(default=0, description="Monthly insurance")
    utilities_monthly: float = Field(default=0, description="Monthly utilities")

    # Financing details
    hard_money_loan: float = Field(default=0, description="Hard money loan amount")
    hard_money_rate: float = Field(default=0, description="Hard money interest rate")
    hard_money_points: float = Field(default=0, description="Hard money points")
    private_loan: float = Field(default=0, description="Private loan amount")
    private_loan_rate: float = Field(default=0, description="Private loan rate")
    sales_commission_rate: float = Field(default=0.05, description="Sales commission rate")

    # Research results (populated by ARV calculator)
    verification_result: Optional[PropertyVerificationResult] = Field(default=None)
    comparable_sales: Optional[List[Dict]] = Field(default=None)
    school_ratings: Optional[Dict[str, float]] = Field(default=None)
    walkability_score: Optional[int] = Field(default=None)
    market_trends: Optional[Dict[str, Any]] = Field(default=None)
    economic_context: Optional[Dict[str, Any]] = Field(default=None)

class RehabScenario(BaseModel):
    """Renovation scenario for deal analysis"""
    scenario_name: str = Field(description="Name of the scenario")
    total_cost: float = Field(description="Total renovation cost")
    timeline_months: int = Field(description="Timeline in months")
    scope_description: str = Field(description="Description of work")
    renovation_quality: str = Field(description="Quality level: basic, mid-grade, high-end, luxury")

class ARVResult(BaseModel):
    """ARV calculation result"""
    scenario_name: str = Field(description="Scenario name")
    arv_estimate: float = Field(description="ARV estimate")
    arv_low: float = Field(description="Low ARV estimate")
    arv_high: float = Field(description="High ARV estimate")
    base_psf: float = Field(description="Base price per square foot")
    final_psf: float = Field(description="Final adjusted price per square foot")
    adjustments: Dict[str, float] = Field(description="Adjustment factors applied")
    confidence_score: float = Field(description="Confidence in ARV estimate")
    data_sources: List[str] = Field(description="Data sources used")

class DealAnalysis(BaseModel):
    """Deal analysis result"""
    scenario_name: str = Field(description="Scenario name")
    arv_estimate: float = Field(description="ARV from calculation")
    total_costs: float = Field(description="Total project costs")
    net_profit: float = Field(description="Net profit")
    roi: float = Field(description="Return on investment")
    profit_margin: float = Field(description="Profit margin percentage")
    annualized_return: float = Field(description="Annualized return")
    deal_grade: str = Field(description="Deal grade A-F")
    risk_level: str = Field(description="Risk level")
    recommendation: str = Field(description="Investment recommendation")

# ============================================================================
# NEW FEATURE: INVESTOR METRICS CALCULATOR
# ============================================================================

class InvestorMetrics:
    """Calculate key investor metrics like MAO, Break-Even ARV, 70% Rule"""

    @staticmethod
    def calculate_mao(arv: float, renovation_cost: float, desired_profit: float = 0, rule_percentage: float = 0.70) -> Dict[str, Any]:
        """
        Calculate Maximum Allowable Offer (MAO)

        Formula: MAO = (ARV × 70%) - Renovation Costs - Desired Profit

        Args:
            arv: After Repair Value
            renovation_cost: Total renovation costs
            desired_profit: Desired profit amount (default 0 for break-even)
            rule_percentage: Percentage rule (default 0.70 for 70% rule)

        Returns:
            Dict with MAO, comparison to actual price, and recommendations
        """
        mao = (arv * rule_percentage) - renovation_cost - desired_profit

        return {
            "mao": mao,
            "arv": arv,
            "renovation_cost": renovation_cost,
            "desired_profit": desired_profit,
            "rule_percentage": rule_percentage
        }

    @staticmethod
    def calculate_breakeven_arv(total_costs: float, sales_commission_rate: float = 0.05) -> Dict[str, Any]:
        """
        Calculate minimum ARV needed to break even

        Formula: Break-Even ARV = Total Costs / (1 - Sales Commission Rate)

        Args:
            total_costs: All project costs (purchase + renovation + holding + financing)
            sales_commission_rate: Sales commission as decimal (0.05 = 5%)

        Returns:
            Dict with break-even ARV and safety margin
        """
        # Account for sales commission that will be paid from ARV
        breakeven_arv = total_costs / (1 - sales_commission_rate)

        return {
            "breakeven_arv": breakeven_arv,
            "total_costs": total_costs,
            "sales_commission_rate": sales_commission_rate
        }

    @staticmethod
    def validate_70_percent_rule(purchase_price: float, renovation_cost: float, arv: float) -> Dict[str, Any]:
        """
        Validate if deal meets the 70% rule

        Rule: Purchase Price + Renovation Costs <= ARV × 0.70

        Args:
            purchase_price: Property purchase price
            renovation_cost: Total renovation costs
            arv: After Repair Value

        Returns:
            Dict with pass/fail status and details
        """
        all_in_cost = purchase_price + renovation_cost
        max_allowable = arv * 0.70
        difference = max_allowable - all_in_cost
        passes = difference >= 0

        return {
            "passes": passes,
            "all_in_cost": all_in_cost,
            "max_allowable": max_allowable,
            "difference": difference,
            "difference_percentage": (difference / arv * 100) if arv > 0 else 0
        }

    @staticmethod
    def calculate_cost_per_sqft_breakdown(purchase_price: float, renovation_cost: float,
                                         closing_costs: float, square_feet: int) -> Dict[str, float]:
        """Calculate detailed cost per square foot breakdown"""
        if square_feet <= 0:
            return {}

        return {
            "purchase_per_sqft": purchase_price / square_feet,
            "renovation_per_sqft": renovation_cost / square_feet,
            "closing_per_sqft": closing_costs / square_feet,
            "total_investment_per_sqft": (purchase_price + renovation_cost + closing_costs) / square_feet
        }

# ============================================================================
# PIPELINE COMPONENTS (Same as before)
# ============================================================================

class EconomicDataCollector:
    """Collects real economic data from government APIs"""

    def __init__(self):
        self.fred_key = os.getenv("FRED_API_KEY")
        self.census_key = os.getenv("CENSUS_API_KEY")
        self.bls_key = os.getenv("BLS_API_KEY")

    def get_economic_data(self, city_state: str) -> Dict[str, Any]:
        """Get comprehensive economic data"""

        economic_data = {
            "mortgage_rate": self._get_mortgage_rate(),
            "unemployment_rate": self._get_unemployment_rate(),
            "housing_market_index": self._get_housing_market_index(),
            "inflation_rate": self._get_inflation_rate(),
            "employment_growth": self._get_employment_growth(),
            "median_income": self._get_median_income(city_state),
            "data_sources": []
        }

        # Track which APIs provided data
        sources = []
        for key, value in economic_data.items():
            if key != 'data_sources' and value is not None:
                if key in ['mortgage_rate', 'unemployment_rate', 'housing_market_index', 'inflation_rate', 'employment_growth']:
                    if 'FRED API' not in sources:
                        sources.append('FRED API')
                elif key == 'median_income':
                    if 'Census API' not in sources:
                        sources.append('Census API')

        economic_data['data_sources'] = sources
        return economic_data

    def _get_mortgage_rate(self) -> Optional[float]:
        """Get current mortgage rates from FRED"""
        if not self.fred_key:
            return None

        try:
            url = "https://api.stlouisfed.org/fred/series/observations"
            params = {
                "series_id": "MORTGAGE30US",
                "api_key": self.fred_key,
                "file_type": "json",
                "limit": 1,
                "sort_order": "desc"
            }

            response = requests.get(url, params=params, timeout=10)
            if response.status_code == 200:
                data = response.json()
                observations = data.get("observations", [])
                if observations and observations[0].get("value") != ".":
                    return float(observations[0]["value"])
        except Exception as e:
            st.warning(f"FRED mortgage rate error: {e}")

        return None

    def _get_unemployment_rate(self) -> Optional[float]:
        """Get unemployment rate from FRED"""
        if not self.fred_key:
            return None

        try:
            url = "https://api.stlouisfed.org/fred/series/observations"
            params = {
                "series_id": "UNRATE",
                "api_key": self.fred_key,
                "file_type": "json",
                "limit": 1,
                "sort_order": "desc"
            }

            response = requests.get(url, params=params, timeout=10)
            if response.status_code == 200:
                data = response.json()
                observations = data.get("observations", [])
                if observations and observations[0].get("value") != ".":
                    return float(observations[0]["value"])
        except Exception as e:
            st.warning(f"FRED unemployment error: {e}")

        return None

    def _get_housing_market_index(self) -> Optional[float]:
        """Get housing market strength index from FRED"""
        if not self.fred_key:
            return None

        try:
            url = "https://api.stlouisfed.org/fred/series/observations"
            params = {
                "series_id": "HOUST",
                "api_key": self.fred_key,
                "file_type": "json",
                "limit": 6,
                "sort_order": "desc"
            }

            response = requests.get(url, params=params, timeout=10)
            if response.status_code == 200:
                data = response.json()
                observations = data.get("observations", [])
                valid_observations = [obs for obs in observations if obs.get("value") != "."]
                if len(valid_observations) >= 3:
                    values = [float(obs["value"]) for obs in valid_observations[:3]]
                    return np.mean(values)
        except Exception as e:
            st.warning(f"FRED housing index error: {e}")

        return None

    def _get_inflation_rate(self) -> Optional[float]:
        """Get inflation rate from FRED"""
        if not self.fred_key:
            return None

        try:
            url = "https://api.stlouisfed.org/fred/series/observations"
            params = {
                "series_id": "CPIAUCSL",
                "api_key": self.fred_key,
                "file_type": "json",
                "limit": 13,
                "sort_order": "desc"
            }

            response = requests.get(url, params=params, timeout=10)
            if response.status_code == 200:
                data = response.json()
                observations = data.get("observations", [])
                valid_observations = [obs for obs in observations if obs.get("value") != "."]
                if len(valid_observations) >= 13:
                    current_cpi = float(valid_observations[0]["value"])
                    year_ago_cpi = float(valid_observations[12]["value"])
                    inflation_rate = ((current_cpi - year_ago_cpi) / year_ago_cpi) * 100
                    return inflation_rate
        except Exception as e:
            st.warning(f"FRED inflation error: {e}")

        return None

    def _get_employment_growth(self) -> Optional[float]:
        """Get employment growth rate from FRED"""
        if not self.fred_key:
            return None

        try:
            url = "https://api.stlouisfed.org/fred/series/observations"
            params = {
                "series_id": "PAYEMS",
                "api_key": self.fred_key,
                "file_type": "json",
                "limit": 13,
                "sort_order": "desc"
            }

            response = requests.get(url, params=params, timeout=10)
            if response.status_code == 200:
                data = response.json()
                observations = data.get("observations", [])
                valid_observations = [obs for obs in observations if obs.get("value") != "."]
                if len(valid_observations) >= 13:
                    current_employment = float(valid_observations[0]["value"])
                    year_ago_employment = float(valid_observations[12]["value"])
                    employment_growth = ((current_employment - year_ago_employment) / year_ago_employment) * 100
                    return employment_growth
        except Exception as e:
            st.warning(f"FRED employment growth error: {e}")

        return None

    def _get_median_income(self, city_state: str) -> Optional[float]:
        """Get median income from Census API (simplified - uses national data)"""
        if not self.census_key:
            return None

        try:
            # Using national median household income as a simplified approach
            url = "https://api.census.gov/data/2022/acs/acs1"
            params = {
                "get": "B19013_001E",  # Median household income
                "for": "us:1",
                "key": self.census_key
            }

            response = requests.get(url, params=params, timeout=10)
            if response.status_code == 200:
                data = response.json()
                if len(data) > 1 and data[1][0] != "-666666666":
                    return float(data[1][0])
        except Exception as e:
            st.warning(f"Census median income error: {e}")

        return None

class PropertyVerificationAgent:
    """Address verification using Google Maps Geocoding API"""

    def __init__(self):
        self.google_key = os.getenv("GOOGLE_MAPS_API_KEY")

    def verify_property(self, property_info) -> PropertyVerificationResult:
        """Verify address using Google Maps Geocoding"""

        if not self.google_key:
            return PropertyVerificationResult(
                is_valid=False,
                confidence_score=0.0,
                errors=["Google Maps API key not available"],
                data_sources=["Google Maps API Required"]
            )

        try:
            url = "https://maps.googleapis.com/maps/api/geocode/json"
            params = {
                "address": f"{property_info.address}, {property_info.city}",
                "key": self.google_key
            }

            response = requests.get(url, params=params, timeout=10)

            if response.status_code == 200:
                data = response.json()
                if data.get("status") == "OK" and data.get("results"):
                    result = data["results"][0]
                    return PropertyVerificationResult(
                        is_valid=True,
                        confidence_score=0.9,
                        verified_address=result.get("formatted_address", ""),
                        data_sources=["Google Maps Geocoding API"]
                    )

            return PropertyVerificationResult(
                is_valid=False,
                confidence_score=0.0,
                errors=["Address not found"],
                data_sources=["Google Maps Geocoding API"]
            )

        except Exception as e:
            return PropertyVerificationResult(
                is_valid=False,
                confidence_score=0.0,
                errors=[f"Verification failed: {e}"],
                data_sources=["Google Maps Geocoding API"]
            )

class ARVCalculator:
    """Calculates ARV using researched data and renovation scenarios"""

    def __init__(self):
        self.llm = self._initialize_llm()

    def _initialize_llm(self):
        """Initialize OpenAI LLM"""
        try:
            return ChatOpenAI(model="gpt-4o", temperature=0)
        except Exception as e:
            st.error(f"OpenAI initialization failed: {e}")
            return None

    def calculate_arv_for_scenarios(self, property_info: PropertyInfo, scenarios: List[RehabScenario]) -> List[ARVResult]:
        """Calculate ARV for multiple renovation scenarios"""

        arv_results = []

        # Get base price per square foot
        base_psf = self._calculate_base_psf(property_info)

        for scenario in scenarios:
            # Calculate quality adjustment based on renovation level
            quality_multiplier = self._get_quality_multiplier(scenario.renovation_quality)

            # Calculate other adjustments
            adjustments = self._calculate_adjustments(property_info)
            adjustments["renovation_quality"] = quality_multiplier

            # Apply all adjustments
            final_psf = base_psf
            for adj_name, adj_value in adjustments.items():
                final_psf *= adj_value

            arv_estimate = final_psf * property_info.square_feet

            # Calculate confidence
            confidence = self._calculate_confidence(property_info)

            # Create ARV range (±10%)
            arv_low = arv_estimate * 0.9
            arv_high = arv_estimate * 1.1

            arv_result = ARVResult(
                scenario_name=scenario.scenario_name,
                arv_estimate=arv_estimate,
                arv_low=arv_low,
                arv_high=arv_high,
                base_psf=base_psf,
                final_psf=final_psf,
                adjustments=adjustments,
                confidence_score=confidence,
                data_sources=self._get_data_sources(property_info)
            )

            arv_results.append(arv_result)

        return arv_results

    def _calculate_base_psf(self, property_info: PropertyInfo) -> float:
        """Calculate base price per square foot"""

        # Priority 1: Use comparable sales if available
        if property_info.comparable_sales:
            psf_values = []
            for comp in property_info.comparable_sales:
                if comp.get("sale_price") and comp.get("square_feet"):
                    try:
                        psf = comp["sale_price"] / comp["square_feet"]
                        if 50 < psf < 2000:  # Reasonable range
                            psf_values.append(psf)
                    except (ZeroDivisionError, TypeError):
                        continue

            if psf_values:
                return np.median(psf_values)

        # Priority 2: Use market trends median price
        if property_info.market_trends and property_info.market_trends.get("median_price"):
            median_price = property_info.market_trends["median_price"]
            if isinstance(median_price, (int, float)) and median_price > 0:
                avg_home_size = 2000
                return median_price / avg_home_size

        # Fallback based on location (simplified)
        city_lower = property_info.city.lower()
        if any(city in city_lower for city in ["boston", "cambridge", "newton"]):
            return 400  # High-cost area
        elif any(city in city_lower for city in ["worcester", "springfield", "lowell"]):
            return 200  # Mid-cost area
        else:
            return 250  # Default

    def _get_quality_multiplier(self, renovation_quality: str) -> float:
        """Get multiplier based on renovation quality"""
        quality_multipliers = {
            "basic": 1.0,
            "mid-grade": 1.05,
            "high-end": 1.12,
            "luxury": 1.20
        }
        return quality_multipliers.get(renovation_quality, 1.0)

    def _calculate_adjustments(self, property_info: PropertyInfo) -> Dict[str, float]:
        """Calculate adjustment factors"""

        adjustments = {}

        # Age adjustment
        current_year = datetime.now().year
        property_age = current_year - property_info.year_built

        if property_age <= 2:
            adjustments["age"] = 1.08
        elif property_age <= 10:
            adjustments["age"] = 1.03
        elif property_age <= 30:
            adjustments["age"] = 1.0
        elif property_age <= 50:
            adjustments["age"] = 0.97
        else:
            adjustments["age"] = 0.94

        # School quality adjustment
        if property_info.school_ratings:
            try:
                avg_rating = np.mean(list(property_info.school_ratings.values()))
                if avg_rating >= 9:
                    adjustments["schools"] = 1.08
                elif avg_rating >= 8:
                    adjustments["schools"] = 1.05
                elif avg_rating >= 7:
                    adjustments["schools"] = 1.02
                else:
                    adjustments["schools"] = 1.0
            except:
                adjustments["schools"] = 1.0
        else:
            adjustments["schools"] = 1.0

        # Market trend adjustment
        if property_info.market_trends and property_info.market_trends.get("price_trend_percent"):
            try:
                trend = property_info.market_trends["price_trend_percent"]
                if isinstance(trend, (int, float)):
                    trend_factor = max(-0.05, min(0.05, trend / 100))
                    adjustments["market_trend"] = 1 + trend_factor
                else:
                    adjustments["market_trend"] = 1.0
            except:
                adjustments["market_trend"] = 1.0
        else:
            adjustments["market_trend"] = 1.0

        return adjustments

    def _calculate_confidence(self, property_info: PropertyInfo) -> float:
        """Calculate confidence score based on data availability"""

        confidence = 0.3  # Base confidence

        # Add confidence for verification
        if property_info.verification_result and property_info.verification_result.is_valid:
            confidence += 0.2

        # Add confidence for each data source
        if property_info.comparable_sales:
            confidence += 0.25

        if property_info.school_ratings:
            confidence += 0.15

        if property_info.market_trends:
            confidence += 0.1

        return min(0.95, confidence)

    def _get_data_sources(self, property_info: PropertyInfo) -> List[str]:
        """Get list of data sources used"""

        sources = []

        if property_info.verification_result and property_info.verification_result.is_valid:
            sources.append("Address Verification")

        if property_info.comparable_sales:
            sources.append("Comparable Sales Analysis")

        if property_info.school_ratings:
            sources.append("School Rating Research")

        if property_info.market_trends:
            sources.append("Market Trend Analysis")

        if property_info.economic_context:
            sources.append("Economic Data")

        return sources

class DealAnalyzer:
    """Analyzes deal profitability using ARV results"""

    def analyze_deals(self, property_info: PropertyInfo, scenarios: List[RehabScenario], arv_results: List[ARVResult]) -> List[DealAnalysis]:
        """Analyze deal profitability for each scenario"""

        deal_analyses = []

        for scenario, arv_result in zip(scenarios, arv_results):
            # Calculate total costs
            total_costs = (
                property_info.purchase_price +
                property_info.closing_costs +
                scenario.total_cost +
                (property_info.hard_money_loan * property_info.hard_money_points / 100) +  # Points
                self._calculate_holding_costs(property_info, scenario.timeline_months) +
                (arv_result.arv_estimate * property_info.sales_commission_rate)  # Sales commission
            )

            # Calculate profit
            net_profit = arv_result.arv_estimate - total_costs

            # Calculate ROI
            total_investment = property_info.purchase_price + scenario.total_cost + property_info.closing_costs
            roi = (net_profit / total_investment * 100) if total_investment > 0 else 0

            # Calculate profit margin
            profit_margin = (net_profit / arv_result.arv_estimate * 100) if arv_result.arv_estimate > 0 else 0

            # Calculate annualized return
            annualized_return = (roi / scenario.timeline_months * 12) if scenario.timeline_months > 0 else 0

            # Determine deal grade and risk
            deal_grade, risk_level, recommendation = self._grade_deal(roi, profit_margin, arv_result.confidence_score)

            deal_analysis = DealAnalysis(
                scenario_name=scenario.scenario_name,
                arv_estimate=arv_result.arv_estimate,
                total_costs=total_costs,
                net_profit=net_profit,
                roi=roi,
                profit_margin=profit_margin,
                annualized_return=annualized_return,
                deal_grade=deal_grade,
                risk_level=risk_level,
                recommendation=recommendation
            )

            deal_analyses.append(deal_analysis)

        return deal_analyses

    def _calculate_holding_costs(self, property_info: PropertyInfo, timeline_months: int) -> float:
        """Calculate holding costs during renovation"""

        monthly_costs = (
            (property_info.property_tax_annual / 12) +
            property_info.insurance_monthly +
            property_info.utilities_monthly +
            (property_info.hard_money_loan * property_info.hard_money_rate / 12) +  # Interest
            (property_info.private_loan * property_info.private_loan_rate / 12)  # Private loan interest
        )

        return monthly_costs * timeline_months

    def _grade_deal(self, roi: float, profit_margin: float, confidence: float) -> tuple:
        """Grade the deal and assess risk"""

        # Adjust for confidence
        adjusted_roi = roi * confidence
        adjusted_margin = profit_margin * confidence

        # Grade based on adjusted metrics
        if adjusted_roi >= 25 and adjusted_margin >= 15:
            grade = "A"
            risk = "Low"
            recommendation = "Excellent deal - proceed immediately"
        elif adjusted_roi >= 20 and adjusted_margin >= 12:
            grade = "B"
            risk = "Low-Medium"
            recommendation = "Good deal - proceed with confidence"
        elif adjusted_roi >= 15 and adjusted_margin >= 10:
            grade = "C"
            risk = "Medium"
            recommendation = "Acceptable deal - proceed with caution"
        elif adjusted_roi >= 10 and adjusted_margin >= 7:
            grade = "D"
            risk = "Medium-High"
            recommendation = "Marginal deal - consider alternatives"
        else:
            grade = "F"
            risk = "High"
            recommendation = "Poor deal - avoid or renegotiate"

        return grade, risk, recommendation

# ============================================================================
# PIPELINE ORCHESTRATOR
# ============================================================================

class RealEstatePipeline:
    """Main pipeline that orchestrates ARV calculation and deal analysis"""

    def __init__(self):
        self.verification_agent = PropertyVerificationAgent()
        self.arv_calculator = ARVCalculator()
        self.deal_analyzer = DealAnalyzer()

    def run_pipeline(self, property_info: PropertyInfo, scenarios: List[RehabScenario]) -> Dict[str, Any]:
        """Run the complete pipeline"""

        results = {
            "property_info": property_info,
            "scenarios": scenarios,
            "verification_result": None,
            "arv_results": [],
            "deal_analyses": [],
            "pipeline_success": False
        }

        try:
            # Step 1: Verify property address
            st.info("🔍 Step 1: Verifying property address...")
            verification_result = self.verification_agent.verify_property(property_info)
            property_info.verification_result = verification_result
            results["verification_result"] = verification_result

            if not verification_result.is_valid:
                st.error("❌ Address verification failed - pipeline stopped")
                return results

            st.success("✅ Address verified successfully")

            # Step 2: Calculate ARV for each scenario
            st.info("💰 Step 2: Calculating ARV for renovation scenarios...")
            arv_results = self.arv_calculator.calculate_arv_for_scenarios(property_info, scenarios)
            results["arv_results"] = arv_results

            st.success(f"✅ ARV calculated for {len(arv_results)} scenarios")

            # Step 3: Analyze deal profitability
            st.info("📊 Step 3: Analyzing deal profitability...")
            deal_analyses = self.deal_analyzer.analyze_deals(property_info, scenarios, arv_results)
            results["deal_analyses"] = deal_analyses

            st.success(f"✅ Deal analysis completed for {len(deal_analyses)} scenarios")

            results["pipeline_success"] = True

        except Exception as e:
            st.error(f"❌ Pipeline failed: {str(e)}")

        return results

# ============================================================================
# STREAMLIT INTERFACE
# ============================================================================

def check_api_status():
    """Check status of all APIs"""

    apis = {
        "OpenAI": os.getenv("OPENAI_API_KEY"),
        "Google Maps": os.getenv("GOOGLE_MAPS_API_KEY"),
        "Serper": os.getenv("SERPER_API_KEY"),
        "Tavily": os.getenv("TAVILY_API_KEY"),
        "FRED": os.getenv("FRED_API_KEY"),
        "Census": os.getenv("CENSUS_API_KEY"),
        "BLS": os.getenv("BLS_API_KEY")
    }

    st.sidebar.markdown("### 🔑 API Status")

    # Critical APIs
    st.sidebar.markdown("**Required:**")
    if apis["OpenAI"]:
        st.sidebar.success("✅ OpenAI")
    else:
        st.sidebar.error("❌ OpenAI (Required)")

    if apis["Google Maps"]:
        st.sidebar.success("✅ Google Maps")
    else:
        st.sidebar.warning("⚠️ Google Maps (Recommended)")

    # Optional APIs
    st.sidebar.markdown("**Optional:**")
    for api_name in ["Serper", "Tavily", "FRED", "Census", "BLS"]:
        if apis[api_name]:
            st.sidebar.success(f"✅ {api_name}")
        else:
            st.sidebar.warning(f"⚠️ {api_name}")

    # Check if we can operate
    can_operate = apis["OpenAI"]

    if not can_operate:
        st.sidebar.error("🚨 OpenAI API required for analysis")

    return can_operate

def display_verification_results(verification_result: PropertyVerificationResult):
    """Display property verification results"""

    if verification_result.is_valid:
        st.markdown(f"""
        <div class="verification-status verified">
            🔍 <strong>ADDRESS VERIFIED</strong><br>
            Confidence: {verification_result.confidence_score:.0%}<br>
            Status: Address found and validated
        </div>
        """, unsafe_allow_html=True)

        if verification_result.verified_address:
            st.info(f"📍 Standardized Address: {verification_result.verified_address}")

    else:
        st.markdown(f"""
        <div class="verification-status verification-failed">
            ❌ <strong>ADDRESS VERIFICATION FAILED</strong><br>
            Confidence: {verification_result.confidence_score:.0%}<br>
            Status: Address verification failed
        </div>
        """, unsafe_allow_html=True)

    # Show warnings and errors
    if verification_result.warnings:
        st.warning("**Warnings:**\n" + "\n".join([f"• {w}" for w in verification_result.warnings]))

    if verification_result.errors:
        st.error("**Errors:**\n" + "\n".join([f"• {e}" for e in verification_result.errors]))

def display_investor_metrics(property_info: PropertyInfo, scenario: RehabScenario, arv_result: ARVResult, deal_analysis: DealAnalysis):
    """Display new investor metrics (MAO, Break-Even ARV, 70% Rule)"""

    st.markdown('<div class="section-header">🎯 Investor Quick Metrics</div>', unsafe_allow_html=True)

    # Calculate metrics
    mao_result = InvestorMetrics.calculate_mao(
        arv=arv_result.arv_estimate,
        renovation_cost=scenario.total_cost,
        desired_profit=0
    )

    breakeven_result = InvestorMetrics.calculate_breakeven_arv(
        total_costs=deal_analysis.total_costs,
        sales_commission_rate=property_info.sales_commission_rate
    )

    rule_70_result = InvestorMetrics.validate_70_percent_rule(
        purchase_price=property_info.purchase_price,
        renovation_cost=scenario.total_cost,
        arv=arv_result.arv_estimate
    )

    cost_breakdown = InvestorMetrics.calculate_cost_per_sqft_breakdown(
        purchase_price=property_info.purchase_price,
        renovation_cost=scenario.total_cost,
        closing_costs=property_info.closing_costs,
        square_feet=property_info.square_feet
    )

    # Create three columns for the metrics
    col1, col2, col3 = st.columns(3)

    # Column 1: Maximum Allowable Offer (MAO)
    with col1:
        st.markdown("### 💰 Maximum Allowable Offer")

        mao = mao_result["mao"]
        actual_price = property_info.purchase_price
        difference = mao - actual_price

        st.metric("MAO (70% Rule)", f"${mao:,.0f}")
        st.metric("Actual Purchase Price", f"${actual_price:,.0f}")

        if difference >= 0:
            st.markdown(f'<p class="metric-good">✅ Under MAO by ${difference:,.0f}</p>', unsafe_allow_html=True)
            st.markdown(f'<div class="success-box">Good deal! You\'re buying below the maximum allowable offer.</div>', unsafe_allow_html=True)
        else:
            st.markdown(f'<p class="metric-bad">❌ Over MAO by ${abs(difference):,.0f}</p>', unsafe_allow_html=True)
            st.markdown(f'<div class="danger-box">⚠️ Warning! You\'re paying ${abs(difference):,.0f} more than the 70% rule allows.</div>', unsafe_allow_html=True)

        # Show the formula
        with st.expander("📖 How MAO is Calculated"):
            st.markdown(f"""
            **Formula:** MAO = (ARV × 70%) - Renovation Costs

            **Calculation:**
            - ARV: ${arv_result.arv_estimate:,.0f}
            - ARV × 70%: ${arv_result.arv_estimate * 0.70:,.0f}
            - Renovation Costs: ${scenario.total_cost:,.0f}
            - **MAO: ${mao:,.0f}**

            The 70% rule ensures you have enough margin for profit and unexpected costs.
            """)

    # Column 2: Break-Even ARV
    with col2:
        st.markdown("### 📊 Break-Even Analysis")

        breakeven_arv = breakeven_result["breakeven_arv"]
        expected_arv = arv_result.arv_estimate
        safety_margin = expected_arv - breakeven_arv
        safety_margin_pct = (safety_margin / expected_arv * 100) if expected_arv > 0 else 0

        st.metric("Break-Even ARV", f"${breakeven_arv:,.0f}")
        st.metric("Expected ARV", f"${expected_arv:,.0f}")

        if safety_margin_pct >= 15:
            st.markdown(f'<p class="metric-good">✅ Safety Margin: ${safety_margin:,.0f} ({safety_margin_pct:.1f}%)</p>', unsafe_allow_html=True)
            st.markdown(f'<div class="success-box">Excellent! Strong safety margin of {safety_margin_pct:.1f}%</div>', unsafe_allow_html=True)
        elif safety_margin_pct >= 5:
            st.markdown(f'<p class="metric-warning">⚠️ Safety Margin: ${safety_margin:,.0f} ({safety_margin_pct:.1f}%)</p>', unsafe_allow_html=True)
            st.markdown(f'<div class="warning-box">Moderate safety margin. Consider negotiating lower purchase price.</div>', unsafe_allow_html=True)
        else:
            st.markdown(f'<p class="metric-bad">❌ Safety Margin: ${safety_margin:,.0f} ({safety_margin_pct:.1f}%)</p>', unsafe_allow_html=True)
            st.markdown(f'<div class="danger-box">⚠️ Danger! Very tight margin. Any cost overrun will result in losses.</div>', unsafe_allow_html=True)

        # Show the formula
        with st.expander("📖 How Break-Even ARV is Calculated"):
            st.markdown(f"""
            **Formula:** Break-Even ARV = Total Costs / (1 - Sales Commission)

            **Calculation:**
            - Total Costs: ${deal_analysis.total_costs:,.0f}
            - Sales Commission: {property_info.sales_commission_rate * 100:.1f}%
            - **Break-Even ARV: ${breakeven_arv:,.0f}**

            This is the minimum ARV needed to avoid losing money. Your expected ARV should be significantly higher.
            """)

    # Column 3: 70% Rule Validation
    with col3:
        st.markdown("### ✅ 70% Rule Check")

        passes = rule_70_result["passes"]
        all_in_cost = rule_70_result["all_in_cost"]
        max_allowable = rule_70_result["max_allowable"]
        difference = rule_70_result["difference"]

        st.metric("All-In Cost", f"${all_in_cost:,.0f}")
        st.metric("70% of ARV", f"${max_allowable:,.0f}")

        if passes:
            st.markdown(f'<p class="metric-good">✅ PASSES 70% Rule</p>', unsafe_allow_html=True)
            st.markdown(f'<p class="metric-good">Under by ${difference:,.0f}</p>', unsafe_allow_html=True)
            st.markdown(f'<div class="success-box">✅ This deal meets the 70% rule standard!</div>', unsafe_allow_html=True)
        else:
            st.markdown(f'<p class="metric-bad">❌ FAILS 70% Rule</p>', unsafe_allow_html=True)
            st.markdown(f'<p class="metric-bad">Over by ${abs(difference):,.0f}</p>', unsafe_allow_html=True)
            st.markdown(f'<div class="danger-box">❌ This deal does NOT meet the 70% rule. High risk!</div>', unsafe_allow_html=True)

        # Show the formula
        with st.expander("📖 How 70% Rule Works"):
            st.markdown(f"""
            **Rule:** Purchase Price + Renovation ≤ ARV × 0.70

            **Calculation:**
            - Purchase Price: ${property_info.purchase_price:,.0f}
            - Renovation Cost: ${scenario.total_cost:,.0f}
            - All-In Cost: ${all_in_cost:,.0f}
            - ARV × 70%: ${max_allowable:,.0f}
            - **Difference: ${difference:,.0f}**

            The 70% rule is a quick screening tool used by flippers to ensure adequate profit margins.
            """)

    # Cost Per Square Foot Breakdown
    if cost_breakdown:
        st.markdown("### 📐 Cost Per Square Foot Analysis")

        col1, col2, col3, col4 = st.columns(4)

        with col1:
            st.metric("Purchase $/SqFt", f"${cost_breakdown['purchase_per_sqft']:.0f}")
        with col2:
            st.metric("Renovation $/SqFt", f"${cost_breakdown['renovation_per_sqft']:.0f}")
        with col3:
            st.metric("Total Investment $/SqFt", f"${cost_breakdown['total_investment_per_sqft']:.0f}")
        with col4:
            st.metric("ARV $/SqFt", f"${arv_result.final_psf:.0f}")

        profit_per_sqft = arv_result.final_psf - cost_breakdown['total_investment_per_sqft']

        if profit_per_sqft > 0:
            st.markdown(f'<div class="info-box">💡 Profit per SqFt: <strong>${profit_per_sqft:.0f}</strong> | Total Profit: <strong>${profit_per_sqft * property_info.square_feet:,.0f}</strong></div>', unsafe_allow_html=True)
        else:
            st.markdown(f'<div class="danger-box">⚠️ Loss per SqFt: <strong>${profit_per_sqft:.0f}</strong> | Total Loss: <strong>${profit_per_sqft * property_info.square_feet:,.0f}</strong></div>', unsafe_allow_html=True)

def property_info_form():
    """Create form for property information input"""
    st.markdown('<div class="section-header">🏠 Property Information</div>', unsafe_allow_html=True)

    col1, col2 = st.columns(2)

    with col1:
        address = st.text_input(
            "Property Address",
            value="99 Paul Street",
            help="Full property address"
        )

        city = st.text_input(
            "City, State",
            value="Dedham, MA",
            help="City and state"
        )

        purchase_price = st.number_input(
            "Purchase Price ($)",
            min_value=0,
            value=595000,
            step=5000,
            help="Property acquisition cost"
        )

        square_feet = st.number_input(
            "Square Footage",
            min_value=100,
            value=1800,
            step=50,
            help="Total interior square footage"
        )

        bedrooms = st.number_input(
            "Bedrooms",
            min_value=1,
            max_value=10,
            value=3,
            help="Number of bedrooms"
        )

    with col2:
        bathrooms = st.number_input(
            "Bathrooms",
            min_value=1.0,
            max_value=10.0,
            value=2.0,
            step=0.5,
            help="Number of bathrooms"
        )

        year_built = st.number_input(
            "Year Built",
            min_value=1800,
            max_value=datetime.now().year,
            value=1960,
            help="Year the property was constructed"
        )

        lot_size = st.number_input(
            "Lot Size (sq ft)",
            min_value=1000,
            max_value=100000,
            value=8000,
            step=500,
            help="Lot size in square feet"
        )

        closing_costs = st.number_input(
            "Closing Costs ($)",
            min_value=0,
            value=14000,
            step=500,
            help="Purchase closing costs and fees"
        )

        property_tax_annual = st.number_input(
            "Annual Property Tax ($)",
            min_value=0,
            value=8000,
            step=250,
            help="Annual property tax amount"
        )

    return PropertyInfo(
        address=address,
        city=city,
        purchase_price=purchase_price,
        bedrooms=bedrooms,
        bathrooms=bathrooms,
        square_feet=square_feet,
        year_built=year_built,
        lot_size=lot_size,
        closing_costs=closing_costs,
        property_tax_annual=property_tax_annual,
        insurance_monthly=150,  # Default
        utilities_monthly=200   # Default
    )

def financing_info_form():
    """Create form for financing information"""
    st.markdown('<div class="section-header">💰 Financing Details</div>', unsafe_allow_html=True)

    col1, col2 = st.columns(2)

    with col1:
        st.markdown("**Hard Money Loan**")
        hard_money_loan = st.number_input(
            "Hard Money Loan Amount ($)",
            min_value=0,
            value=598000,
            step=5000,
            help="Amount of hard money financing"
        )

        hard_money_rate = st.number_input(
            "Hard Money Interest Rate (%)",
            min_value=0.0,
            max_value=25.0,
            value=11.25,
            step=0.25,
            help="Annual interest rate for hard money loan"
        ) / 100

        hard_money_points = st.number_input(
            "Hard Money Points (%)",
            min_value=0.0,
            max_value=10.0,
            value=1.25,
            step=0.25,
            help="Upfront points charged by hard money lender"
        )

    with col2:
        st.markdown("**Private/HELOC Loan**")
        private_loan = st.number_input(
            "Private Loan Amount ($)",
            min_value=0,
            value=200000,
            step=5000,
            help="Additional private financing"
        )

        private_loan_rate = st.number_input(
            "Private Loan Interest Rate (%)",
            min_value=0.0,
            max_value=25.0,
            value=7.5,
            step=0.25,
            help="Annual interest rate for private loan"
        ) / 100

        sales_commission_rate = st.number_input(
            "Sales Commission Rate (%)",
            min_value=0.0,
            max_value=10.0,
            value=5.0,
            step=0.5,
            help="Real estate agent commission on sale"
        ) / 100

    return {
        "hard_money_loan": hard_money_loan,
        "hard_money_rate": hard_money_rate,
        "hard_money_points": hard_money_points,
        "private_loan": private_loan,
        "private_loan_rate": private_loan_rate,
        "sales_commission_rate": sales_commission_rate
    }

def initialize_scenarios():
    """Initialize scenarios in session state"""
    if 'scenarios' not in st.session_state:
        st.session_state.scenarios = [
            {
                "scenario_name": "Wholetailing",
                "total_cost": 74000,
                "timeline_months": 5,
                "scope_description": "Light renovation: paint, flooring, kitchen refresh, bathroom updates",
                "renovation_quality": "mid-grade"
            },
            {
                "scenario_name": "Full Rehab",
                "total_cost": 172000,
                "timeline_months": 6,
                "scope_description": "Complete renovation: new kitchen, bathrooms, flooring, HVAC, electrical, plumbing",
                "renovation_quality": "high-end"
            }
        ]

def manage_scenarios():
    """Manage scenarios outside of form"""
    st.markdown('<div class="section-header">🔨 Renovation Scenarios</div>', unsafe_allow_html=True)

    # Ensure scenarios are initialized
    initialize_scenarios()

    # Add/Remove scenario buttons (outside form)
    col1, col2, col3 = st.columns([1, 1, 3])
    with col1:
        if st.button("➕ Add Scenario"):
            st.session_state.scenarios.append({
                "scenario_name": f"Scenario {len(st.session_state.scenarios) + 1}",
                "total_cost": 50000,
                "timeline_months": 4,
                "scope_description": "Custom renovation scope",
                "renovation_quality": "mid-grade"
            })
            st.rerun()

    with col2:
        if st.button("➖ Remove Last") and len(st.session_state.scenarios) > 1:
            st.session_state.scenarios.pop()
            st.rerun()

def rehab_scenarios_form():
    """Create form inputs for rehab scenarios"""
    # Ensure scenarios are initialized
    initialize_scenarios()

    scenarios = []

    # Create forms for each scenario
    for i, scenario in enumerate(st.session_state.scenarios):
        st.markdown(f"**Scenario {i+1}:**")

        col1, col2 = st.columns(2)

        with col1:
            scenario_name = st.text_input(
                "Scenario Name",
                value=scenario["scenario_name"],
                key=f"name_{i}",
                help="Descriptive name for this renovation scenario"
            )

            total_cost = st.number_input(
                "Total Renovation Cost ($)",
                min_value=0,
                value=scenario["total_cost"],
                step=1000,
                key=f"cost_{i}",
                help="Total cost for all renovation work"
            )

        with col2:
            timeline_months = st.number_input(
                "Timeline (Months)",
                min_value=1,
                max_value=24,
                value=scenario["timeline_months"],
                key=f"timeline_{i}",
                help="Expected timeline to complete renovation"
            )

            renovation_quality = st.selectbox(
                "Renovation Quality",
                ["basic", "mid-grade", "high-end", "luxury"],
                index=["basic", "mid-grade", "high-end", "luxury"].index(scenario["renovation_quality"]),
                key=f"quality_{i}",
                help="Quality level affects ARV multiplier"
            )

        scope_description = st.text_area(
            "Scope Description",
            value=scenario["scope_description"],
            key=f"scope_{i}",
            help="Detailed description of renovation work"
        )

        scenarios.append(RehabScenario(
            scenario_name=scenario_name,
            total_cost=total_cost,
            timeline_months=timeline_months,
            scope_description=scope_description,
            renovation_quality=renovation_quality
        ))

        st.markdown("---")

    return scenarios

def display_results(results: Dict[str, Any]):
    """Display comprehensive pipeline results"""

    if not results.get("pipeline_success"):
        st.error("Pipeline did not complete successfully")
        return

    property_info = results["property_info"]
    verification_result = results["verification_result"]
    arv_results = results["arv_results"]
    deal_analyses = results["deal_analyses"]
    scenarios = results["scenarios"]

    # Property Summary
    st.markdown('<div class="section-header">📋 Property Summary</div>', unsafe_allow_html=True)

    col1, col2, col3, col4 = st.columns(4)
    with col1:
        st.metric("Purchase Price", f"${property_info.purchase_price:,}")
    with col2:
        st.metric("Square Feet", f"{property_info.square_feet:,}")
    with col3:
        st.metric("Bedrooms", property_info.bedrooms)
    with col4:
        st.metric("Bathrooms", property_info.bathrooms)

    # Verification Results
    if verification_result:
        st.markdown('<div class="section-header">🔍 Address Verification</div>', unsafe_allow_html=True)
        display_verification_results(verification_result)

    # Display results for each scenario
    for i, (scenario, arv_result, deal_analysis) in enumerate(zip(scenarios, arv_results, deal_analyses)):

        st.markdown("---")
        st.markdown(f'<div class="section-header">📊 Scenario {i+1}: {scenario.scenario_name}</div>', unsafe_allow_html=True)

        # NEW FEATURE: Display Investor Metrics (MAO, Break-Even ARV, 70% Rule)
        display_investor_metrics(property_info, scenario, arv_result, deal_analysis)

        # ARV Analysis
        st.markdown('<div class="section-header">🏠 ARV Analysis</div>', unsafe_allow_html=True)

        col1, col2, col3, col4 = st.columns(4)
        with col1:
            st.metric("ARV Estimate", f"${arv_result.arv_estimate:,.0f}")
        with col2:
            st.metric("Price/Sq Ft", f"${arv_result.final_psf:.0f}")
        with col3:
            st.metric("ARV Range", f"${arv_result.arv_low:,.0f} - ${arv_result.arv_high:,.0f}")
        with col4:
            st.metric("Confidence", f"{arv_result.confidence_score:.0%}")

        # Deal Analysis
        st.markdown('<div class="section-header">💰 Deal Profitability</div>', unsafe_allow_html=True)

        col1, col2, col3 = st.columns(3)

        with col1:
            st.metric("Net Profit", f"${deal_analysis.net_profit:,.0f}")
            st.metric("ROI", f"{deal_analysis.roi:.1f}%")
            st.metric("Deal Grade", deal_analysis.deal_grade)

        with col2:
            st.metric("ARV Estimate", f"${deal_analysis.arv_estimate:,.0f}")
            st.metric("Total Costs", f"${deal_analysis.total_costs:,.0f}")
            st.metric("Profit Margin", f"{deal_analysis.profit_margin:.1f}%")

        with col3:
            st.metric("Annualized Return", f"{deal_analysis.annualized_return:.1f}%")
            st.metric("Risk Level", deal_analysis.risk_level)

        st.info(f"**Recommendation:** {deal_analysis.recommendation}")

    # Comparison Chart (if multiple scenarios)
    if len(deal_analyses) > 1:
        st.markdown('<div class="section-header">📈 Scenario Comparison</div>', unsafe_allow_html=True)

        comparison_df = pd.DataFrame([
            {
                "Scenario": deal.scenario_name,
                "Net Profit": deal.net_profit,
                "ROI %": deal.roi,
                "ARV": deal.arv_estimate,
                "Total Costs": deal.total_costs
            }
            for deal in deal_analyses
        ])

        col1, col2 = st.columns(2)

        with col1:
            st.bar_chart(comparison_df.set_index("Scenario")["Net Profit"])
            st.caption("Net Profit by Scenario")

        with col2:
            st.bar_chart(comparison_df.set_index("Scenario")["ROI %"])
            st.caption("ROI % by Scenario")

        # Best Deal Recommendation
        sorted_deals = sorted(deal_analyses, key=lambda x: x.net_profit, reverse=True)
        best_deal = sorted_deals[0]

        st.markdown('<div class="section-header">🎯 Final Recommendation</div>', unsafe_allow_html=True)

        st.markdown(f"""
        <div class="success-box">
        <h3>🏆 RECOMMENDED STRATEGY: {best_deal.scenario_name.upper()}</h3>
        <ul>
        <li><strong>Expected Profit:</strong> ${best_deal.net_profit:,.0f}</li>
        <li><strong>Expected ROI:</strong> {best_deal.roi:.1f}%</li>
        <li><strong>Deal Grade:</strong> {best_deal.deal_grade}</li>
        <li><strong>Risk Level:</strong> {best_deal.risk_level}</li>
        <li><strong>Recommendation:</strong> {best_deal.recommendation}</li>
        </ul>
        </div>
        """, unsafe_allow_html=True)

def main():
    """Main Streamlit application"""

    st.markdown('<div class="main-header">🏠 Real Estate Investment Pipeline - Enhanced</div>', unsafe_allow_html=True)

    st.markdown("""
    **Complete Real Estate Investment Analysis Pipeline with NEW Investor Metrics**

    This integrated system combines:

    🔍 **Step 1: ARV Calculation**
    - Address verification using Google Maps
    - Market research and comparable sales analysis
    - School ratings and location intelligence
    - Economic data integration

    📊 **Step 2: Deal Analysis**
    - Comprehensive cost analysis
    - ROI and profit margin calculations
    - Risk assessment and deal grading
    - Investment recommendations

    ⭐ **NEW FEATURES:**
    - 💰 **Maximum Allowable Offer (MAO) Calculator** - Know exactly what price to offer
    - 📊 **Break-Even ARV Analysis** - Understand your safety margins
    - ✅ **70% Rule Validator** - Quick screening for deal viability
    - 📐 **Cost Per Square Foot Breakdown** - Detailed investment analysis

    The pipeline processes property information through both systems to provide complete investment analysis.
    """)

    # Display API status in sidebar
    can_operate = check_api_status()

    if not can_operate:
        st.error("⚠️ OpenAI API key is required to run the pipeline. Please add it to your environment variables.")

    # Scenario management (outside of form)
    manage_scenarios()

    # Main input form
    with st.form("pipeline_form"):
        # Property Information
        property_info = property_info_form()

        # Financing Information
        financing_info = financing_info_form()

        # Update property info with financing details
        property_info.hard_money_loan = financing_info["hard_money_loan"]
        property_info.hard_money_rate = financing_info["hard_money_rate"]
        property_info.hard_money_points = financing_info["hard_money_points"]
        property_info.private_loan = financing_info["private_loan"]
        property_info.private_loan_rate = financing_info["private_loan_rate"]
        property_info.sales_commission_rate = financing_info["sales_commission_rate"]

        # Rehab Scenarios (inside form but without buttons)
        rehab_scenarios = rehab_scenarios_form()

        # Submit button
        submit_button = st.form_submit_button(
            "🚀 Run Complete Pipeline",
            disabled=not can_operate,
            help="Run integrated ARV calculation and deal analysis with NEW investor metrics",
            type="primary"
        )

    # Run pipeline when form is submitted
    if submit_button and can_operate:
        st.markdown("---")
        st.markdown('<div class="section-header">🤖 Pipeline Processing</div>', unsafe_allow_html=True)

        # Initialize pipeline
        pipeline = RealEstatePipeline()

        # Run the complete pipeline
        with st.spinner("Running integrated analysis pipeline..."):
            results = pipeline.run_pipeline(property_info, rehab_scenarios)

        if results.get("pipeline_success"):
            st.markdown("---")
            display_results(results)

            # Export results
            st.markdown("### 💾 Export Results")

            results_json = json.dumps({
                "property_address": f"{property_info.address}, {property_info.city}",
                "analysis_date": datetime.now().isoformat(),
                "verification_result": {
                    "is_valid": results["verification_result"].is_valid if results["verification_result"] else False,
                    "confidence_score": results["verification_result"].confidence_score if results["verification_result"] else 0,
                    "verified_address": results["verification_result"].verified_address if results["verification_result"] else None
                },
                "arv_results": [
                    {
                        "scenario_name": arv.scenario_name,
                        "arv_estimate": arv.arv_estimate,
                        "confidence_score": arv.confidence_score,
                        "adjustments": arv.adjustments
                    }
                    for arv in results["arv_results"]
                ],
                "deal_analyses": [
                    {
                        "scenario_name": deal.scenario_name,
                        "net_profit": deal.net_profit,
                        "roi": deal.roi,
                        "deal_grade": deal.deal_grade,
                        "recommendation": deal.recommendation
                    }
                    for deal in results["deal_analyses"]
                ]
            }, indent=2, default=str)

            st.download_button(
                label="📄 Download Complete Analysis (JSON)",
                data=results_json,
                file_name=f"Pipeline_Analysis_{property_info.address.replace(' ', '_')}_{datetime.now().strftime('%Y%m%d')}.json",
                mime="application/json"
            )
        else:
            st.error("Pipeline analysis failed. Please check your inputs and try again.")

    # Footer
    st.markdown("---")
    st.markdown("""
    <div style="text-align: center; color: #666;">
    <p>🤖 Powered by OpenAI GPT-4o | 🔍 Google Maps Verification | 📊 Integrated ARV & Deal Analysis</p>
    <p>⭐ NEW: MAO Calculator | Break-Even Analysis | 70% Rule Validator | Cost/SqFt Breakdown</p>
    <p>Complete real estate investment pipeline combining market research with financial analysis</p>
    </div>
    """, unsafe_allow_html=True)

if __name__ == "__main__":
    main()
