from . import ERRORS, Session, belongs, home, instant, machine, obj, readonly


def discover(root, warn):
    path = home('ZCODE_HOME', '.zcode') / 'cli/db/db.sqlite'
    if not path.is_file():
        return
    with readonly(path) as db:
        fields = {c[1] for c in db.execute('PRAGMA table_info(session)')}
        selected = ['id', 'directory'] + sorted(fields & {'owner_project_path', 'time_created',
                    'time_updated', 'time_deleted', 'time_archived', 'parent_id'})
        for row in db.execute('SELECT ' + ','.join(selected) + ' FROM session'):
            row = dict(row)
            if row.get('time_deleted') or row.get('parent_id') or row.get('time_archived'):
                continue
            if not belongs(row['directory'] or row.get('owner_project_path'), root):
                continue
            session = Session('zcode', str(row['id']), instant(row.get('time_updated')))
            sql = """SELECT m.id, m.time_created, m.data, p.data
                     FROM message m JOIN part p ON p.message_id=m.id
                     WHERE m.session_id=? AND p.session_id=?
                     ORDER BY m.time_created,m.id,p.time_created,p.id"""
            parts = {}
            for mid, created, msg, part in db.execute(sql, (row['id'], row['id'])):
                try:
                    m = obj(msg)
                    if m.get('role') != 'user' or machine(m) or m.get('visibility') in ('model-only','hidden'):
                        continue
                    semantics = obj(m.get('semantics'))
                    if semantics.get('origin', 'real_user') != 'real_user' or semantics.get('uiVisibility') == 'hidden':
                        continue
                    p = obj(part)
                    if p.get('type') == 'text' and not machine(p) and isinstance(p.get('text'), str):
                        parts.setdefault((mid, created), []).append(p['text'])
                except ERRORS:
                    warn('ZCode 有无法解析的消息，已跳过')
            for (_, created), chunks in parts.items():
                session.add('\n'.join(chunks), created)
            yield session
