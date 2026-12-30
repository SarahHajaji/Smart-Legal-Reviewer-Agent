"""Per-document-type configuration. Add a type here to extend the platform."""
def _t(title, head, body, optional=(), recommended=(), parties=(), date="تاريخ المستند", citations=False):
    fields = [*head, *body, *optional, *recommended]
    return {"title": title, "head": head, "body": body, "fields": fields, "parties": list(parties),
            "optional": list(optional), "recommended": list(recommended),
            "required": [*head, *body], "date": date, "citations_required": citations}

TYPES = {
    "memo": _t("مذكرة قانونية", ["رقم المرجع", "تاريخ المذكرة", "تاريخ الواقعة", "الطرف المعني"],
               ["الوقائع", "الأسانيد", "الطلبات"], parties=["الطرف المعني"], date="تاريخ المذكرة", citations=True),
    "contract": _t("عقد", ["رقم المرجع", "تاريخ المستند", "الطرف الأول", "الطرف الثاني"],
                   ["موضوع العقد", "الالتزامات", "المقابل المالي", "المدة"],
                   optional=["الأسانيد"], recommended=["إنهاء العقد", "تسوية النزاعات"], parties=["الطرف الأول", "الطرف الثاني"]),
    "agreement": _t("اتفاقية", ["رقم المرجع", "تاريخ المستند", "الطرف الأول", "الطرف الثاني"],
                    ["الغرض", "الالتزامات", "المدة"], optional=["الأسانيد"],
                    recommended=["السرية", "تسوية النزاعات"], parties=["الطرف الأول", "الطرف الثاني"]),
    "report": _t("تقرير قانوني", ["رقم المرجع", "تاريخ المستند", "الموضوع"],
                 ["الوقائع", "التحليل", "التوصيات"], optional=["الأسانيد"]),
    "general": _t("مستند قانوني", ["عنوان المستند"], ["نص المستند"], optional=["تاريخ المستند", "الأسانيد"]),
}
LABELS = {"memo": "مذكرة قانونية", "contract": "عقد", "agreement": "اتفاقية",
          "report": "تقرير قانوني", "general": "مستند عام"}
ORDINALS = ["أولا", "ثانيا", "ثالثا", "رابعا", "خامسا", "سادسا", "سابعا", "ثامنا"]
DRAFT_MARK = " (مسودة أولية غير معتمدة)"
