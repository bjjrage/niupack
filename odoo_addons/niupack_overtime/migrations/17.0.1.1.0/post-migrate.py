def migrate(cr, version):
    # Preserve the original reviewer and timestamp of previously closed months.
    cr.execute("""
        UPDATE niupack_overtime_record r
           SET approved_at = m.closed_at, approved_by = m.closed_by
          FROM niupack_overtime_month m
         WHERE r.month_id = m.id AND m.closed_at IS NOT NULL
           AND r.effective_out IS NOT NULL AND r.approved_at IS NULL
    """)
