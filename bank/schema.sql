-- DBA migration, once per database. Publish only reconciled per-owner reports.
CREATE SCHEMA chat;
GO
CREATE TABLE chat.Projections (
    owner uniqueidentifier NOT NULL,
    snapshot uniqueidentifier NOT NULL,
    payload nvarchar(max) NOT NULL,
    CONSTRAINT PK_chat PRIMARY KEY(owner,snapshot),
    CONSTRAINT CK_json CHECK (ISJSON(payload)=1 AND DATALENGTH(payload)<=4000000),
    CONSTRAINT CK_owner CHECK (JSON_VALUE(payload,'$.owner') IS NOT NULL AND
        LOWER(CONVERT(nvarchar(36),owner))=LOWER(JSON_VALUE(payload,'$.owner'))),
    CONSTRAINT CK_snapshot CHECK (JSON_VALUE(payload,'$.snapshot') IS NOT NULL AND
        LOWER(CONVERT(nvarchar(36),snapshot))=LOWER(JSON_VALUE(payload,'$.snapshot')))
);
GO
CREATE FUNCTION chat.visible(@owner uniqueidentifier)
RETURNS TABLE WITH SCHEMABINDING AS
RETURN SELECT 1 AS allowed WHERE
    @owner=TRY_CONVERT(uniqueidentifier,CONVERT(nvarchar(36),SESSION_CONTEXT(N'owner')));
GO
CREATE SECURITY POLICY chat.only_owner
ADD FILTER PREDICATE chat.visible(owner) ON chat.Projections,
ADD BLOCK PREDICATE chat.visible(owner) ON chat.Projections AFTER INSERT,
ADD BLOCK PREDICATE chat.visible(owner) ON chat.Projections AFTER UPDATE
WITH (STATE=ON);
GO
CREATE ROLE chat_reader;
GRANT SELECT ON chat.Projections TO chat_reader;
DENY INSERT,UPDATE,DELETE ON chat.Projections TO chat_reader;
GO
CREATE ROLE chat_publisher;
GRANT INSERT ON chat.Projections TO chat_publisher;
DENY UPDATE,DELETE ON chat.Projections TO chat_publisher;
GO
GRANT VIEW DEFINITION ON OBJECT::chat.only_owner TO chat_reader;
GO
