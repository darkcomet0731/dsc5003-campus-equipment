import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import DBAPIError, IntegrityError
from starlette.exceptions import HTTPException


class AppError(Exception):
    def __init__(self, status: int, code: str, message: str):
        self.status, self.code, self.message = status, code, message
        super().__init__(message)


def database_error(error: DBAPIError) -> AppError:
    state = getattr(error.orig, 'sqlstate', None)
    constraint = getattr(getattr(error.orig, 'diag', None), 'constraint_name', '')
    if state == '23505':
        messages = {
            'uq_equipment_units_asset_code': '资产编号已存在',
            'uq_categories_name': '分类名称已存在',
            'uq_users_email': '邮箱已存在',
            'uq_loans_reservation': '该预约已有借用记录',
        }
        return AppError(409, 'UNIQUE_CONFLICT', messages.get(constraint, '唯一字段重复'))
    if state in {'23503', '23001'}:
        return AppError(409, 'REFERENCE_CONFLICT', '关联记录不存在或仍被其他记录引用')
    if state in {'23502', '23514', '22001', '22003', '22007', '22008'}:
        return AppError(422, 'DATA_CONSTRAINT', '数据不符合字段或完整性约束')
    if state in {'55P03', '40P01', '40001', '57014'}:
        return AppError(409, 'RETRY_REQUIRED', '数据库操作繁忙，请刷新后重试')
    return AppError(503, 'DATABASE_UNAVAILABLE', '数据库暂时不可用')


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(Exception)
    async def unexpected_error_handler(request: Request, error: Exception):
        request_id = getattr(request.state, 'request_id', '')
        logging.getLogger('app.errors').error('Unhandled %s request_id=%s',
            type(error).__name__, request_id)
        headers = {'X-Request-ID': request_id}
        # Starlette's outer ServerErrorMiddleware renders this response after
        # user CORS middleware has unwound. Apply the same allowlist to 500s.
        origin = request.headers.get('origin')
        allowed = request.app.state.settings.cors_origins
        if origin and (origin in allowed or '*' in allowed):
            headers.update({
                'Access-Control-Allow-Origin': '*' if '*' in allowed else origin,
                'Access-Control-Expose-Headers': 'X-Request-ID', 'Vary': 'Origin',
            })
        return JSONResponse(status_code=500, content={
            'code': 'INTERNAL_ERROR', 'message': '服务器内部错误'
        }, headers=headers)

    @app.exception_handler(AppError)
    async def app_error_handler(request: Request, error: AppError):
        headers = {'WWW-Authenticate': 'Bearer'} if error.status == 401 else None
        return JSONResponse(status_code=error.status, headers=headers,
                            content={'code': error.code, 'message': error.message})

    @app.exception_handler(RequestValidationError)
    async def validation_handler(request: Request, error: RequestValidationError):
        # Omit sensitive input from validation errors.
        errors = [{'loc': list(item['loc']), 'message': item['msg'], 'type': item['type']}
                  for item in error.errors()]
        return JSONResponse(status_code=422, content={
            'code': 'VALIDATION_ERROR', 'message': '请求参数有误', 'errors': errors
        })

    @app.exception_handler(HTTPException)
    async def http_error_handler(request: Request, error: HTTPException):
        code = {404: 'NOT_FOUND', 405: 'METHOD_NOT_ALLOWED', 401: 'UNAUTHORIZED',
                403: 'FORBIDDEN'}.get(error.status_code, 'HTTP_ERROR')
        return JSONResponse(status_code=error.status_code, headers=error.headers,
                            content={'code': code, 'message': str(error.detail)})
