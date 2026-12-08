from django.urls import path

from . import views

urlpatterns = [
    path("payroll", views.PayrollOverviewView.as_view(), name="payroll"),
    path("payroll/history", views.PayrollHistoryView.as_view(), name="payroll-history"),
    path("payroll/pay/<uuid:pk>", views.PaySetView.as_view(), name="payroll-pay"),
    path("payroll/pay/<uuid:pk>/preview", views.PayPreviewView.as_view(), name="payroll-pay-preview"),
    path("payroll/lines/<uuid:pk>", views.LineView.as_view(), name="payroll-line"),
    path(
        "payroll/lines/<uuid:pk>/corrections", views.CorrectionCreateView.as_view(), name="payroll-correction"
    ),
    path("payroll/corrections/<uuid:pk>/decide", views.CorrectionDecideView.as_view(), name="payroll-decide"),
    path("payroll/runs/<uuid:pk>/submit", views.SubmitView.as_view(), name="payroll-submit"),
    path("payroll/runs/<uuid:pk>/hr-decision", views.HrDecisionView.as_view(), name="payroll-hr-decision"),
    path("payroll/runs/<uuid:pk>/finalise", views.FinaliseView.as_view(), name="payroll-finalise"),
    path("payroll/review-queue", views.ReviewQueueView.as_view(), name="payroll-review-queue"),
    path(
        "payroll/anomalies/<uuid:pk>/decide", views.AnomalyDecideView.as_view(), name="payroll-anomaly-decide"
    ),
    path("payroll/rules", views.PayRulesView.as_view(), name="payroll-rules"),
    path("payroll/payslips", views.PayslipListView.as_view(), name="payroll-payslips"),
    path("payroll/payslips/<uuid:pk>", views.PayslipDetailView.as_view(), name="payroll-payslip"),
    path("payroll/payslips/<uuid:pk>/pdf", views.PayslipPdfView.as_view(), name="payroll-payslip-pdf"),
    path("payroll/policies", views.PayPolicyView.as_view(), name="payroll-policies"),
    path("payroll/policies/<uuid:pk>", views.PayPolicyView.as_view(), name="payroll-policy"),
]
