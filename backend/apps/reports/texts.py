# ruff: noqa: E501  (generated text catalogue)
"""Fixed texts of the module 07 PDF (headings, labels) in Mongolian and English.

Module names and questions repeat ``frontend/messages/{mn,en}.json`` (``modules.*``), because
the backend image does not ship the frontend; generated from those catalogues.
"""

from __future__ import annotations

TEXT: dict[str, dict[str, str]] = {
    "mn": {
        "title": "Ойн менежментийн тайлан",
        "subtitle": "Монголын ойн мэдээллийн систем (MFIS) — модуль 07",
        "area": "Талбай",
        "summary": "1. Хураангуй",
        "map_caption": "Модны бүрхэвч (ESA WorldCover 2021; бараан ногоон ≥ 50%, цайвар 10–49%) ба бүсийн хил.",
        "results": "2. Модуль тус бүрийн үр дүн",
        "recommendations": "3. Дүрэмд суурилсан зөвлөмж",
        "rule": "Нөхцөл",
        "advice": "Зөвлөмж",
        "methods": "4. Арга зүй ба нарийвчлал",
        "methods_note": "Тоо бүр нэгж, итгэлийн түвшин, огноо, арга, эх сурвалжтай. Загварын нарийвчлалыг бие даасан шалгалтаар (10 км блок CV, цаг хугацааны holdout, лавлах түүвэр — Olofsson 2014) тооцсон; дэлгэрэнгүйг docs/methods.md ба загварын картаас үзнэ үү.",
        "sources": "5. Эх сурвалж",
        "ci": "95% итгэх завсар",
        "confidence": "Итгэлийн түвшин",
        "as_of": "Огноо",
        "method": "Арга",
        "data": "Өгөгдөл",
        "no_value": "Энэ бүсэд тоон үр дүн гараагүй.",
        "outside": "Энэ модулийн загвар зөвхөн туршилтын бүсэд тооцогдсон; энэ бүс хамрагдаагүй.",
        "generated": "Үүсгэсэн",
        "version": "Системийн хувилбар",
        "disclaimer": "Энэ нь шийдэл гаргахад туслах төсөл бөгөөд албан ёсны ой зохион байгуулалтын төлөвлөгөө биш. Мэргэжилтний баталгаажуулалт шаардлагатай.",
        "page": "Хуудас",
        "pilot_warning": "Анхааруулга: туршилтын бүсэд мэдрэмтгий байдлын газрын зураг түймрийг санамсаргүйгээс муу эрэмбэлсэн (ROC-AUC {auc}, 95% CI {lo}–{hi}). Газрын зургийг ганцаараа шийдвэрт ашиглахгүй.",
    },
    "en": {
        "title": "Forest management report",
        "subtitle": "Mongolian Forest Intelligence System (MFIS) — module 07",
        "area": "Area",
        "summary": "1. Summary",
        "map_caption": "Tree cover (ESA WorldCover 2021; dark green >= 50%, light 10–49%) and the area outline.",
        "results": "2. Results by module",
        "recommendations": "3. Rule-based recommendations",
        "rule": "Condition",
        "advice": "Recommendation",
        "methods": "4. Methods and accuracy",
        "methods_note": "Every number carries its unit, confidence, date, method and sources. Model accuracy comes from independent validation (10 km block CV, temporal holdout, reference sample — Olofsson 2014); see docs/methods.md and the model cards.",
        "sources": "5. Sources",
        "ci": "95% confidence interval",
        "confidence": "Confidence",
        "as_of": "Date",
        "method": "Method",
        "data": "Data",
        "no_value": "No numeric result for this area.",
        "outside": "This module's model covers the pilot area only; this area is not covered.",
        "generated": "Generated",
        "version": "System version",
        "disclaimer": "This is a decision-support draft, not an official forest management plan. Expert review is required.",
        "page": "Page",
        "pilot_warning": "Warning: in the pilot the susceptibility map ranked fires worse than chance (ROC-AUC {auc}, 95% CI {lo}–{hi}). Do not use the map alone for decisions.",
    },
}

MODULE_TEXT: dict[str, dict[str, dict[str, str]]] = {
    "mn": {
        "m01": {"name": "Ойн зураглал", "question": "Энэ бүсэд хэдэн га ой байна вэ?"},
        "m02": {"name": "Ойн өөрчлөлт", "question": "Ой хэзээ, хэр их хорогдсон бэ?"},
        "m03": {"name": "Түймрийн эрсдэл", "question": "Аль хэсэг түймэрт илүү өртөмтгий вэ?"},
        "m04": {"name": "Ойн эрүүл мэнд", "question": "Ой стресст орж байна уу?"},
        "m05": {"name": "Нөхөн сэргээлт", "question": "Хаана, ямар мод тарих нь тохиромжтой вэ?"},
        "m06": {
            "name": "Өсөлт ба нүүрстөрөгч",
            "question": "Ой хэдий хэмжээний нүүрстөрөгч хадгалж байна вэ?",
        },
    },
    "en": {
        "m01": {
            "name": "Forest mapping",
            "question": "How many hectares of forest are in this area?",
        },
        "m02": {"name": "Forest change", "question": "When and how much forest was lost?"},
        "m03": {"name": "Fire risk", "question": "Which parts are most prone to fire?"},
        "m04": {"name": "Forest health", "question": "Is the forest under stress?"},
        "m05": {"name": "Reforestation", "question": "Where and which trees should be planted?"},
        "m06": {"name": "Growth and carbon", "question": "How much carbon does the forest store?"},
    },
}
