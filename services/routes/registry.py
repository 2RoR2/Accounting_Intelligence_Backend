from .accounting.routes import register as register_accounting
from .admin.routes import register as register_admin
from .bank.routes import register as register_bank
from .documents.routes import register as register_documents
from .erp.routes import register as register_erp
from .queue.routes import register as register_queue
from .reporting.routes import register as register_reporting
from .reporting.financial import register as register_financial_reporting
from .reporting.business_summary import register as register_business_summary
from .reporting.report_pack import register as register_report_pack
from .reporting.list_reports import register as register_list_reports
from .insights.reports import register as register_insights_reports
from .reporting.statement import register as register_statement
from .reporting.evaluation import register as register_evaluation
from .reporting.workload import register as register_workload
from .review.routes import register as register_review
from .security.routes import register as register_security
from .validation.routes import register as register_validation
from .workspace.routes import register as register_workspace
from .demo.routes import register as register_demo
from .effort.routes import register as register_effort
from .imports.routes import register as register_imports
from .home.routes import register as register_home
from .search.routes import register as register_search
from .trace.routes import register as register_trace
from .assistant.routes import register as register_assistant
from .insights.routes import register as register_insights
from .anomalies.routes import register as register_anomalies
from .close.routes import register as register_close
from .close.books_balance import register as register_books_balance
from .collections.routes import register as register_collections
from .agents import register as register_agents

def register_component_routes(router, handlers):
    register_accounting(router, handlers)
    register_admin(router, handlers)
    register_bank(router, handlers)
    register_documents(router, handlers)
    register_erp(router, handlers)
    register_queue(router, handlers)
    register_reporting(router, handlers)
    register_financial_reporting(router)
    register_business_summary(router)
    register_report_pack(router)
    register_list_reports(router)
    register_insights_reports(router)
    register_statement(router)
    register_evaluation(router)
    register_workload(router)
    register_review(router, handlers)
    register_security(router, handlers)
    register_validation(router, handlers)
    register_workspace(router, handlers)
    register_demo(router, handlers)
    register_effort(router, handlers)
    register_imports(router, handlers)
    register_home(router, handlers)
    register_search(router, handlers)
    register_trace(router, handlers)
    register_assistant(router, handlers)
    register_insights(router, handlers)
    register_anomalies(router, handlers)
    register_close(router, handlers)
    register_books_balance(router, handlers)
    register_collections(router, handlers)
    register_agents(router, handlers)
