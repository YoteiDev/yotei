from fastapi import Header, HTTPException, status


async def get_instance_id(x_instance_id: str | None = Header(default=None)) -> str:
    if not x_instance_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="X-Instance-ID header is required",
        )
    return x_instance_id
