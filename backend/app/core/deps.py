from fastapi import Depends, Header, HTTPException, status

from .auth import User, get_current_user


async def get_instance_id(x_instance_id: str | None = Header(default=None)) -> str:
    if not x_instance_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="X-Instance-ID header is required",
        )
    return x_instance_id


def require_instance_role(*roles: str):
    async def checker(
        user: User = Depends(get_current_user),
        instance_id: str = Depends(get_instance_id),
    ) -> User:
        if user.roles.get(instance_id) not in roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Requires one of roles: {', '.join(roles)}",
            )
        return user

    return checker
