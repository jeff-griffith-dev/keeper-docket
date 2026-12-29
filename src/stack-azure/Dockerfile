# Build from repository root (required so shared src/core/prompts/ is bundled):
#   docker build -f src/stack-azure/Dockerfile -t keeper-azure:latest .
FROM mcr.microsoft.com/dotnet/sdk:10.0 AS build
WORKDIR /src

COPY src/stack-azure/src/Keeper.Core/Keeper.Core.csproj src/Keeper.Core/
COPY src/stack-azure/src/Keeper.Infrastructure/Keeper.Infrastructure.csproj src/Keeper.Infrastructure/
COPY src/stack-azure/src/Keeper.Api/Keeper.Api.csproj src/Keeper.Api/
RUN dotnet restore src/Keeper.Api/Keeper.Api.csproj

COPY src/stack-azure/src/Keeper.Core/ src/Keeper.Core/
COPY src/stack-azure/src/Keeper.Infrastructure/ src/Keeper.Infrastructure/
COPY src/stack-azure/src/Keeper.Api/ src/Keeper.Api/
RUN dotnet publish src/Keeper.Api/Keeper.Api.csproj -c Release -o /app/publish --no-restore

FROM mcr.microsoft.com/dotnet/aspnet:10.0 AS runtime
WORKDIR /app
COPY --from=build /app/publish .
COPY src/core/prompts/ /app/src/core/prompts/

ENV ASPNETCORE_URLS=http://+:3002
ENV KEEPER_PROMPT_PATH=/app/src/core/prompts/extract_commitments.v1.md
ENV KEEPER_STAGING_DB=/data/keeper-azure-staging.db
RUN mkdir -p /data

EXPOSE 3002

ENTRYPOINT ["dotnet", "Keeper.Api.dll"]
