from __future__ import annotations


class StockAgentError(Exception):
    """Base domain exception for Stock Research Agent."""


class SymbolResolutionError(StockAgentError):
    """Raised when stock symbol or company name cannot be resolved to a valid market ticker."""


class DataSourceUnavailableError(StockAgentError):
    """Raised when both primary and fallback financial data sources fail for critical market data."""


class ComplianceBlockedError(StockAgentError):
    """Raised when user query violates financial compliance rules (e.g., insider trading / market manipulation)."""


class ModelGatewayExhaustedError(StockAgentError):
    """Raised when both primary and fallback LLM tiers fail."""


class ResearchCancelledError(StockAgentError):
    """Raised when an active research workflow is cancelled by user."""
