Extensions on Aiven for PostgreSQL®
===================================

The following PostgreSQL® extensions are available. Please note that some of the extensions have dependencies and they need to be created in the proper order. Some extensions may require disconnecting the client connection and reconnecting before they are fully available.

To check the details, including the version number of the extension, run ``select * from pg_available_extensions`` in your Aiven for PostgreSQL server.

.. |PG10only| replace:: :bdg-secondary:`PG10 only`
.. |PG11onwards| replace:: :bdg-secondary:`PG11 and newer`
.. |PG11earlier| replace:: :bdg-secondary:`PG11 and earlier`
.. |PG12earlier| replace:: :bdg-secondary:`PG12 and earlier`
.. |PG13onwards| replace:: :bdg-secondary:`PG13 and newer`
.. |PG14only| replace:: :bdg-secondary:`PG14 only`

.. note::
  
   Not all extensions listed in ``pg_available_extensions`` are able to be installed. See :ref:`Superuser-only Extensions<avn_superuser_only_extensions>` for more.

Data types
----------

- `chkpass <https://www.postgresql.org/docs/10/chkpass.html>`__. Data type for auto-encrypted passwords. |PG10only| 
- `citext <https://www.postgresql.org/docs/current/citext.html>`__. Data type for case-insensitive character strings.
- `cube <https://www.postgresql.org/docs/current/cube.html>`__. Data type for multidimensional cubes.
- `hll <https://github.com/citusdata/postgresql-hll>`__. Type for storing ``hyperloglog`` data.  |PG11onwards|
- `hstore <https://www.postgresql.org/docs/current/hstore.html>`__. Data type for storing sets of (key, value) pairs.
- `isn <https://www.postgresql.org/docs/current/isn.html>`__. Data types for international product numbering standards.
- `ltree <https://www.postgresql.org/docs/current/ltree.html>`__. Data type for hierarchical tree-like structures.
- `pgvector <https://github.com/pgvector/pgvector>`__. Type for vector similarity search.  |PG13onwards|
- `seg <https://www.postgresql.org/docs/current/seg.html>`__. Data type for representing line segments or floating-point intervals.
