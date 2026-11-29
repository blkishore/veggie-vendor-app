"""Model Context Protocol (MCP) server exposing Veggie Vendor live tools over Streamable HTTP."""
from datetime import date, timedelta

try:
    from mcp.server.fastmcp import FastMCP as _MCPServerClass
    _IS_MCP_V2 = False
except ImportError:
    from mcp.server.mcpserver import MCPServer as _MCPServerClass
    _IS_MCP_V2 = True

from anomaly_detector import detect_vendor_anomalies
from demand_prediction import build_procurement_list
from models import DailyStock, Order, Product
from product_matcher import ProductMatcher
from text_to_sql import run_three_tier_text_to_sql


def create_mcp_server(flask_app):
    """Create the Veggie Vendor MCP server (compatible with mcp v1 FastMCP and v2 MCPServer)."""
    if _IS_MCP_V2:
        mcp = _MCPServerClass("veggie-vendor-mcp")
    else:
        mcp = _MCPServerClass(
            "veggie-vendor-mcp",
            streamable_http_path="/",
            stateless_http=True,
        )

    @mcp.tool()
    def get_profit_summary(vendor_id: int, stock_date: str | None = None) -> dict:
        """Get daily cost, revenue, and profit summary for a vendor."""
        target = date.fromisoformat(stock_date) if stock_date else date.today()
        with flask_app.app_context():
            entries = DailyStock.query.filter_by(vendor_id=vendor_id, stock_date=target).all()
            cost = round(sum(e.cost_total for e in entries), 2)
            rev = round(sum(e.revenue_total for e in entries), 2)
            return {
                "date": target.isoformat(),
                "total_cost": cost,
                "total_revenue": rev,
                "total_profit": round(rev - cost, 2),
                "items": [e.to_dict() for e in entries],
            }

    @mcp.tool()
    def get_procurement_list(vendor_id: int, target_date: str | None = None) -> dict:
        """Get consolidated next-day procurement recommendations (pre-orders + walk-in ML/heuristic forecast)."""
        target = date.fromisoformat(target_date) if target_date else (date.today() + timedelta(days=1))
        with flask_app.app_context():
            return {
                "date": target.isoformat(),
                "procurement_list": build_procurement_list(vendor_id, target),
            }

    @mcp.tool()
    def get_wastage_and_anomalies(vendor_id: int) -> dict:
        """Detect statistical wastage spikes and sales anomalies over the past 30 days."""
        with flask_app.app_context():
            return {"anomalies": detect_vendor_anomalies(vendor_id)}

    @mcp.tool()
    def match_produce_text(text_query: str) -> dict:
        """Parse free-form multilingual produce text (English/Tamil/Hindi/transliteration) into catalog matches."""
        with flask_app.app_context():
            products = [p.to_dict() for p in Product.query.all()]
            matcher = ProductMatcher(products)
            return {"matches": matcher.parse_list(text_query)}

    @mcp.tool()
    def list_vendor_orders(vendor_id: int, limit: int = 10) -> dict:
        """List recent customer orders for a vendor."""
        with flask_app.app_context():
            orders = (
                Order.query.filter_by(vendor_id=vendor_id)
                .order_by(Order.created_at.desc())
                .limit(limit)
                .all()
            )
            return {"orders": [o.to_dict() for o in orders]}

    @mcp.tool()
    def query_vendor_analytics_sql(vendor_id: int, question: str) -> dict:
        """Run a three-tier guarded read-only analytics query scoped to a vendor."""
        with flask_app.app_context():
            return run_three_tier_text_to_sql(question, vendor_id)

    return mcp


def get_mcp_http_app(mcp):
    """Return the Streamable HTTP ASGI app across mcp v1 and v2."""
    if _IS_MCP_V2:
        return mcp.streamable_http_app(streamable_http_path="/", stateless_http=True)
    return mcp.streamable_http_app()
