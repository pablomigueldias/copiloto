"""Registro de todos os modelos, do núcleo e dos domínios.

Importar este módulo popula ``Base.metadata`` — é o que o Alembic (e o teste
``test_db_schema``) usa para saber quais tabelas devem existir. Domínio novo
precisa aparecer aqui, senão some do autogenerate.
"""
from app.core.db import models  # noqa: F401
from app.dominios.blog import modelos as blog  # noqa: F401
from app.dominios.candidatura import modelos as candidatura  # noqa: F401
from app.dominios.comercial import modelos as comercial  # noqa: F401
from app.dominios.estudo import modelos as estudo  # noqa: F401
