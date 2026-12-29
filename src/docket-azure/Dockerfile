# Build from repository root:
#   docker build -f src/docket-azure/Dockerfile -t docket-azure:latest .
FROM mcr.microsoft.com/dotnet/sdk:9.0 AS build
WORKDIR /src

COPY src/docket-azure/src/Docket.Domain/Docket.Domain.csproj src/Docket.Domain/
COPY src/docket-azure/src/Docket.Infrastructure/Docket.Infrastructure.csproj src/Docket.Infrastructure/
COPY src/docket-azure/src/Docket.Api/Docket.Api.csproj src/Docket.Api/
RUN dotnet restore src/Docket.Api/Docket.Api.csproj

COPY src/docket-azure/src/Docket.Domain/ src/Docket.Domain/
COPY src/docket-azure/src/Docket.Infrastructure/ src/Docket.Infrastructure/
COPY src/docket-azure/src/Docket.Api/ src/Docket.Api/
RUN dotnet publish src/Docket.Api/Docket.Api.csproj -c Release -o /app/publish --no-restore

FROM mcr.microsoft.com/dotnet/aspnet:9.0 AS runtime
WORKDIR /app
COPY --from=build /app/publish .

ENV ASPNETCORE_URLS=http://+:8080
EXPOSE 8080

ENTRYPOINT ["dotnet", "Docket.Api.dll"]
