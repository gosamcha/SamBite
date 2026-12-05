from fastapi import HTTPException

def is_admin(connection,user_id):
    return bool(connection.execute('SELECT 1 FROM public.app_admins WHERE user_id=%s',(user_id,)).fetchone())

def require_admin(connection,user_id):
    if not is_admin(connection,user_id):raise HTTPException(403,'관리자만 사용할 수 있는 기능이에요.')
