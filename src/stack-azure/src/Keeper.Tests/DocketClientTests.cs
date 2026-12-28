using System.Net;
using System.Text;
using FluentAssertions;
using Keeper.Core.Models;
using Keeper.Infrastructure.Docket;
using Xunit;

namespace Keeper.Tests;

public sealed class DocketClientTests
{
    private sealed class RecordingHandler(Func<HttpRequestMessage, Task<HttpResponseMessage>> responder) : HttpMessageHandler
    {
        public List<(HttpMethod Method, string PathAndQuery, string? DevUserHeader, string? Body)> Requests { get; } = [];

        protected override async Task<HttpResponseMessage> SendAsync(HttpRequestMessage request, CancellationToken cancellationToken)
        {
            string? body = request.Content is null ? null : await request.Content.ReadAsStringAsync(cancellationToken);
            string? devUser = request.Headers.TryGetValues("X-Dev-User-Id", out var vals) ? vals.FirstOrDefault() : null;
            Requests.Add((request.Method, request.RequestUri!.PathAndQuery, devUser, body));
            return await responder(request);
        }
    }

    private static HttpResponseMessage JsonResponse(string json, HttpStatusCode code = HttpStatusCode.OK)
        => new(code) { Content = new StringContent(json, Encoding.UTF8, "application/json") };

    [Fact]
    public async Task ListUsers_And_GetOpenItems_ForwardQueryParamsAndDevUserHeader()
    {
        var handler = new RecordingHandler(req =>
        {
            var path = req.RequestUri!.AbsolutePath;
            if (path == "/users")
                return Task.FromResult(JsonResponse("[{\"id\":\"u-1\",\"displayName\":\"Priya Patel\",\"email\":\"priya@example.com\"}]"));
            if (path == "/users/u-1/open-items")
                return Task.FromResult(JsonResponse("[{\"id\":\"ai-1\",\"title\":\"Send proof\",\"responsibleId\":\"u-1\",\"priority\":2,\"status\":\"Open\"}]"));
            return Task.FromResult(JsonResponse("{}", HttpStatusCode.NotFound));
        });

        var client = new DocketClient(new HttpClient(handler) { BaseAddress = new Uri("https://docket.local") });

        var users = await client.ListUsersAsync(q: "priya", actingUserId: "u-1");
        users.Should().ContainSingle(u => u.DisplayName == "Priya Patel");

        var items = await client.GetOpenItemsAsync("u-1", seriesId: "s-1");
        items.Should().ContainSingle(i => i.Title == "Send proof");

        handler.Requests[0].PathAndQuery.Should().Be("/users?q=priya");
        handler.Requests[0].DevUserHeader.Should().Be("u-1");
        handler.Requests[1].PathAndQuery.Should().Be("/users/u-1/open-items?seriesId=s-1");
        handler.Requests[1].DevUserHeader.Should().Be("u-1");
    }

    [Fact]
    public async Task GetDraftMinutes_ReturnsLatestDraftDetail_OrNullWhenNone()
    {
        var handler = new RecordingHandler(req =>
        {
            var pq = req.RequestUri!.PathAndQuery;
            if (pq == "/series/s-1/minutes?status=Draft")
                return Task.FromResult(JsonResponse("[{\"id\":\"m-old\",\"seriesId\":\"s-1\",\"status\":\"Draft\"},{\"id\":\"m-new\",\"seriesId\":\"s-1\",\"status\":\"Draft\"}]"));
            if (pq == "/minutes/m-new")
                return Task.FromResult(JsonResponse("{\"id\":\"m-new\",\"seriesId\":\"s-1\",\"status\":\"Draft\",\"topics\":[]}"));
            if (pq == "/series/s-empty/minutes?status=Draft")
                return Task.FromResult(JsonResponse("[]"));
            return Task.FromResult(JsonResponse("{}", HttpStatusCode.NotFound));
        });

        var client = new DocketClient(new HttpClient(handler) { BaseAddress = new Uri("https://docket.local") });

        var draft = await client.GetDraftMinutesAsync("s-1");
        draft.Should().NotBeNull();
        draft!.Id.Should().Be("m-new");

        var none = await client.GetDraftMinutesAsync("s-empty");
        none.Should().BeNull();
    }

    [Fact]
    public async Task CreateTopic_RejectsInvalidTopicType()
    {
        var handler = new RecordingHandler(_ => Task.FromResult(JsonResponse("{}")));
        var client = new DocketClient(new HttpClient(handler) { BaseAddress = new Uri("https://docket.local") });

        var act = () => client.CreateTopicAsync("m-1", "Bad Topic", "Discussion");
        await act.Should().ThrowAsync<ArgumentException>();
    }

    [Fact]
    public async Task UpdateActionItem_OmitsNullFieldsInPatchBody()
    {
        var handler = new RecordingHandler(_ =>
            Task.FromResult(JsonResponse("{\"id\":\"ai-1\",\"title\":\"Updated\",\"status\":\"Open\",\"priority\":2}")));
        var client = new DocketClient(new HttpClient(handler) { BaseAddress = new Uri("https://docket.local") });

        await client.UpdateActionItemAsync("ai-1", new UpdateActionItemRequest { Title = "Updated", Priority = 2 });

        handler.Requests[0].Method.Should().Be(HttpMethod.Patch);
        handler.Requests[0].Body.Should().Contain("\"title\":\"Updated\"");
        handler.Requests[0].Body.Should().NotContain("dueDate");
        handler.Requests[0].Body.Should().NotContain("status");
    }
}
