"""业务路由汇总：所有模块共用一套资源路由，由领域服务完成分派。"""
from app.routers import diff_workflow, resource

# 工作流专用路由模块必须排在通用资源路由之前注册，
# 避免 /api/diff-workflow/... 被动态模块路由抢先匹配。
ROUTERS = [diff_workflow, resource]
