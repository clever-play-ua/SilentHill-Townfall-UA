// TexExporter
// ------------
// Exports Townfall textures (and optionally full meshes+materials as glTF)
// straight from the live game's Paks/IoStore containers, using the real
// CUE4Parse library (the same one FModel itself is built on) via NuGet -
// not a hand-rolled parser. See 006_TEXTURES/README.md for why this exists
// and what was tried before landing here.
//
// Usage:
//   dotnet run -- textures <paths.txt> <outDir>
//   dotnet run -- mesh <assetPath> <outDir>
//
// <paths.txt>: one in-game object path per line, e.g.
//   Townfall/Content/Townfall/Environment/Props/Misc/ProtestScans/T_Placard_WeNeedJustice_D
// (no .uasset extension, no leading /Game - matches what AssetRegistry.bin
//  and repak/retoc listings print).
//
// Requires: .NET 10 SDK (not just the runtime - `dotnet --list-sdks` must
// show a 10.x entry; install via `winget install Microsoft.DotNet.SDK.10`
// if it's missing). First run will restore CUE4Parse from NuGet (needs
// internet access once; cached under %USERPROFILE%\.nuget\packages after).

using CUE4Parse.FileProvider;
using CUE4Parse.MappingsProvider.Usmap;
using CUE4Parse.UE4.Versions;
using CUE4Parse.UE4.Assets.Exports.Texture;
using CUE4Parse.UE4.Assets.Exports.StaticMesh;
using CUE4Parse.UE4.Assets.Exports.Material;
using CUE4Parse_Conversion;
using CUE4Parse_Conversion.Textures;
using CUE4Parse_Conversion.Options;
using CUE4Parse_Conversion.Writers.UEFormat.Enums;

const string GameDir = @"F:\Games\Townfall_GOG\Townfall\Content\Paks";
const string UsmapPath = @"C:\Users\UserM\Documents\GitHub\SilentHill-Townfall-UA\001_TOOLS\FModel\Townfall.usmap";

if (args.Length < 1)
{
    Console.WriteLine("Usage: dotnet run -- textures <paths.txt> <outDir>");
    Console.WriteLine("       dotnet run -- mesh <assetPath> <outDir>");
    return;
}

var provider = new DefaultFileProvider(GameDir, SearchOption.AllDirectories, isCaseInsensitive: true, new VersionContainer(EGame.GAME_UE5_6));
provider.MappingsContainer = new FileUsmapTypeMappingsProvider(UsmapPath);
provider.Initialize();
provider.Mount();
Console.WriteLine($"Mounted files: {provider.Keys.Count}");

if (args[0] == "textures")
{
    string listFile = args[1];
    string outDir = args[2];
    Directory.CreateDirectory(outDir);

    int ok = 0, fail = 0;
    foreach (var path in File.ReadAllLines(listFile).Select(l => l.Trim()).Where(l => l.Length > 0))
    {
        try
        {
            var tex = provider.LoadPackageObject<UTexture2D>(path);
            var ctex = tex.Decode();
            if (ctex == null) { Console.WriteLine($"FAIL (null decode): {path}"); fail++; continue; }
            var bytes = TextureEncoder.Encode(ctex, ETextureFormat.Png, false, out string ext, 100, 9, false);
            string outPath = Path.Combine(outDir, Path.GetFileName(path) + "." + ext);
            File.WriteAllBytes(outPath, bytes);
            Console.WriteLine($"OK: {path} -> {outPath} ({ctex.Width}x{ctex.Height}, fmt={ctex.PixelFormat})");
            ok++;
        }
        catch (Exception e)
        {
            Console.WriteLine($"FAIL: {path} :: {e.Message}");
            fail++;
        }
    }
    Console.WriteLine($"\nDone. ok={ok} fail={fail}");
}
else if (args[0] == "mesh")
{
    string assetPath = args[1];
    string outDir = args[2];
    Directory.CreateDirectory(outDir);

    var mesh = provider.LoadPackageObject<UStaticMesh>(assetPath);
    Console.WriteLine("Loaded mesh: " + mesh.Name);

    var session = new ExportSession((a, b) => { });
    session.Add(mesh);

    var options = new ExportOptions(
        EMeshFormat.Gltf2, ENaniteMeshFormat.NoNanite, EMeshQuality.Highest,
        ETexturePlatform.DesktopMobile, ETextureFormat.Png, 100,
        false, false, EMaterialDepth.TopLayerOnly, true, false,
        ESocketFormat.None, EFileCompressionFormat.None, 9, false, false);

    var results = await session.RunAsync(outDir, options, null, CancellationToken.None);
    foreach (var r in results) Console.WriteLine("  " + r);
}
else
{
    Console.WriteLine("Unknown mode: " + args[0]);
}
