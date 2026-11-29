using System.Globalization;
using KIYT;

try
{
    var explicitKey = Environment.GetEnvironmentVariable("KIYT_TEST_EXPLICIT_KEY");
    using var client = new Client(
        string.IsNullOrEmpty(explicitKey) ? null : explicitKey,
        Environment.GetEnvironmentVariable("KIYT_TEST_URL")!,
        double.Parse(args[1], CultureInfo.InvariantCulture),
        int.Parse(args[2], CultureInfo.InvariantCulture),
        Environment.GetEnvironmentVariable("KIYT_TEST_LOOPBACK") == "1");
    if (args[0] == "auth")
    {
        var value = await client.Auth.CheckAsync();
        var scopes = value.Scopes.Count > 0 ? string.Join(",", value.Scopes) : "-";
        Console.WriteLine($"OK {value.KeyId} {value.WorkspaceId} {value.Kind} {scopes}");
    }
    else
    {
        var value = await client.Usage.GetAsync();
        Console.WriteLine($"OK {value.KeyId} {value.Requests} {value.AsOf}");
    }
}
catch (ApiError error)
{
    Console.WriteLine($"HTTP {error.StatusCode} {error.Code ?? "-"} {error.RequestId ?? "-"} {error.RetryAfter?.ToString(CultureInfo.InvariantCulture) ?? "-"}");
    Console.Error.WriteLine(error);
}
catch (ClientError error)
{
    Console.WriteLine($"CLIENT {error.Code}");
    Console.Error.WriteLine(error);
}
