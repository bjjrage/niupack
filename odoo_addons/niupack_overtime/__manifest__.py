{
    "name": "NIUPACK | Horas extra",
    "version": "17.0.1.1.0",
    "category": "Human Resources",
    "license": "LGPL-3",
    "depends": ["hr", "portal"],
    "external_dependencies": {"python": ["qrcode"]},
    "data": [
        "security/overtime.xml",
        "security/ir.model.access.csv",
        "views/backend.xml",
        "views/portal.xml",
    ],
    "assets": {
        "web.assets_frontend": ["niupack_overtime/static/src/js/tablet_status.js", "niupack_overtime/static/src/css/portal_history.css"],
        "web.assets_backend": ["niupack_overtime/static/src/js/month_review.js", "niupack_overtime/static/src/xml/month_review.xml"],
    },
    "demo": ["demo/pilot.xml"],
    "installable": True,
}
