# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from typing import List, Optional

from alpha_chain_x.db.database.query.base_query import async_find_by_fields
from alpha_chain_x.db.database.session import get_async_session
from alpha_chain_x.infrastructure.logging.logger_factory import logger
from alpha_chain_x.models.enums.common import DelFlag
from alpha_chain_x.models.enums.exchange_enum import Exchange
from alpha_chain_x.models.pydantic_models.internal.account_dto import UserApiKeyDTO
from alpha_chain_x.models.pydantic_models.response.account_response import ApiKeyItem
from alpha_chain_x.models.sql_models.user_api_keys import UserApiKeys
from alpha_chain_x.utils.serializers import mask_api_key


class UserApiKeysRepo:
    orm_table = UserApiKeys
    out_dto = UserApiKeyDTO

    @classmethod
    async def list_by_user_id(cls, user_id: int) -> List[ApiKeyItem]:
        async with get_async_session() as session:
            api_keys = await async_find_by_fields(
                model_class=cls.orm_table,
                session=session,
                user_id=user_id,
                del_flag=DelFlag.NORMAL.value,
                return_list=True,
            )
            result = []
            for api_key in api_keys:
                item = ApiKeyItem(
                    api_key=mask_api_key(api_key.api_key),
                    name=api_key.name,
                    created_at=api_key.created_at,
                    exchange=api_key.exchange,
                    id=api_key.id,
                )
                result.append(item)

            return result

    @classmethod
    async def get_by_api_key(cls, api_key: str, user_id: int) -> Optional[ApiKeyItem]:
        async with get_async_session() as session:
            api_key_record = await async_find_by_fields(
                model_class=cls.orm_table,
                session=session,
                api_key=api_key,
                user_id=user_id,
                del_flag=DelFlag.NORMAL.value,
            )

            if api_key_record:
                item = ApiKeyItem(
                    api_key=mask_api_key(api_key_record.api_key),
                    created_at=api_key_record.created_at,  # type: ignore
                    exchange=api_key_record.exchange,
                    id=api_key_record.id,
                )
                return item

        return None

    @classmethod
    async def get_raw_by_api_key(
        cls,
        api_key: str,
        user_id: int,
        session,
    ) -> Optional[UserApiKeys]:
        api_key_record = await async_find_by_fields(
            model_class=cls.orm_table,
            session=session,
            api_key=api_key,
            user_id=user_id,
            del_flag=DelFlag.NORMAL.value,
        )
        return api_key_record

    @classmethod
    async def save(
        cls,
        api_key: str,
        name: str,
        api_secret_encrypted: str,
        exchange: str,
        user_id: int,
        passphrase_encrypted: Optional[str] = None,
    ) -> int:
        async with get_async_session() as session:
            api_key_record = UserApiKeys(
                api_key=api_key,
                api_secret_encrypted=api_secret_encrypted,
                exchange=exchange,
                user_id=user_id,
                name=name,
                passphrase_encrypted=passphrase_encrypted,
            )
            session.add(api_key_record)
            await session.flush()

            return api_key_record.id

    @classmethod
    async def delete(cls, api_key_id: int, user_id: int) -> bool:
        async with get_async_session() as session:
            record = await async_find_by_fields(
                model_class=cls.orm_table,
                session=session,
                id=api_key_id,
                user_id=user_id,
            )
            if not record:
                return False

            record.del_flag = DelFlag.DELETED.value
            return True

    @classmethod
    async def get_by_api_id(cls, api_id: int, user_id: int) -> Optional[UserApiKeyDTO]:
        async with get_async_session() as session:
            api_info = await async_find_by_fields(
                model_class=cls.orm_table,
                session=session,
                id=api_id,
                user_id=user_id,
                del_flag=DelFlag.NORMAL.value,
            )
            return UserApiKeyDTO.from_orm(api_info)

    @classmethod
    async def get_raw_by_api_id(
        cls,
        api_id: int,
        user_id: int,
        session,
    ) -> Optional[UserApiKeys]:
        api_key_record = await async_find_by_fields(
            model_class=cls.orm_table,
            session=session,
            id=api_id,
            user_id=user_id,
            del_flag=DelFlag.NORMAL.value,
        )
        return api_key_record

    @classmethod
    async def update_api_key_name(cls, api_id: int, user_id: int, name: str) -> bool:
        async with get_async_session() as session:
            api_key_record = await async_find_by_fields(
                model_class=cls.orm_table,
                session=session,
                id=api_id,
                user_id=user_id,
                del_flag=DelFlag.NORMAL.value,
            )
            if not api_key_record:
                return False

            api_key_record.name = name
            session.add(api_key_record)
            return True

    @classmethod
    async def admin_get_raw_info(cls, api_id: int, session) -> Optional[UserApiKeys]:
        api_key_record = await async_find_by_fields(
            model_class=cls.orm_table,
            session=session,
            id=api_id,
            del_flag=DelFlag.NORMAL.value,
        )
        logger.info(f"admin_get_raw_info: api_id={api_id}, api_key={api_key_record}")
        return api_key_record