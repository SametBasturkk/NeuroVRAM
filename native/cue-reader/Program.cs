using System.Text.Json;
using CUE4Parse.Compression;
using CUE4Parse.Encryption.Aes;
using CUE4Parse.FileProvider;
using CUE4Parse.MappingsProvider.Usmap;
using CUE4Parse.UE4.Pak;
using CUE4Parse.UE4.Versions;
using OodleDotNet;

// Read-only; never emit library exception text (it can contain the key).
var output = Console.OpenStandardOutput();
Console.SetOut(TextWriter.Null);
Console.SetError(TextWriter.Null);
try
{
    if (args.Length < 3 || args[0] is not ("list" or "get" or "types") ||
        args.Length != (args[0] == "list" ? 3 : 4)) return 2;
    EGame game;
    if (args[1] == "wukong") game = EGame.GAME_BlackMythWukong;
    else if (!Enum.TryParse<EGame>("GAME_" + args[1].ToUpperInvariant().Replace('.', '_'), out game)) return 2;
    var oodle = Environment.GetEnvironmentVariable("NEUROVRAM_OODLE_LIBRARY");
    if (!string.IsNullOrEmpty(oodle))
    {
        if (!Path.IsPathFullyQualified(oodle) || !File.Exists(oodle)) return 6;
        // Direct native loader, not Initialize(path) which can download.
        OodleHelper.Initialize(new Oodle(oodle));
    }
    var secret = Console.ReadLine();
    var versions = new VersionContainer(game);
    using var pak = new PakFileReader(args[2], versions);
    FAesKey? key = null;
    if (!string.IsNullOrEmpty(secret))
    {
        if (secret.Length != 64 || !secret.All(Uri.IsHexDigit)) return 3;
        key = new FAesKey("0x" + secret);
        if (!pak.TestAesKey(key)) return 3;
        pak.AesKey = key;
    }
    else if (pak.IsEncrypted) return 3;
    pak.Mount(StringComparer.Ordinal);
    if (args[0] == "list")
        JsonSerializer.Serialize(output, pak.Files.Keys.OrderBy(x => x, StringComparer.Ordinal));
    else
    {
        if (!pak.Files.TryGetValue(args[3], out var file) ||
            file.Size < 0 || file.Size > 128 * 1024 * 1024) return 4;
        if (args[0] == "types")
        {
            // Only the selected archive is registered. Mappings inform the
            // read-only property parser; no cooked assets are serialized here.
            var mappings = Environment.GetEnvironmentVariable("NEUROVRAM_USMAP");
            var provider = new DefaultFileProvider(Path.GetDirectoryName(Path.GetFullPath(args[2]))!,
                SearchOption.TopDirectoryOnly, versions, StringComparer.Ordinal);
            if (!string.IsNullOrEmpty(mappings))
                provider.MappingsContainer = new FileUsmapTypeMappingsProvider(mappings);
            provider.RegisterVfs(args[2]);
            if (key is not null) provider.SubmitKey(pak.EncryptionKeyGuid, key);
            provider.Mount();
            var exports = provider.LoadPackage(args[3]).GetExports().Select(x => x.GetType().Name).ToArray();
            JsonSerializer.Serialize(output, exports);
        }
        else
        {
            var data = file.Read();
            if (data.LongLength != file.Size) return 4;
            output.Write(data);
        }
    }
    return 0;
}
catch { return 5; }
