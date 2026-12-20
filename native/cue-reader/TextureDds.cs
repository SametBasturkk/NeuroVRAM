using CUE4Parse.UE4.Assets.Exports.Texture;
using System.Buffers.Binary;

// Wrap existing, tightly packed PC mip payloads in a DDS header for analysis.
// No conversion, no texture synthesis, no cooked package writing.
static class TextureDds
{
    const int Limit = 128 * 1024 * 1024;
    public static int Write(UTexture2D texture, Stream output)
    {
        var platform = texture.PlatformData;
        if (texture.IsHDR || texture.CookPlatformTilingSettings == ETextureCookPlatformTilingSettings.TCPTS_Tile || platform.VTData is not null || platform.IsCubemap() ||
            platform.GetNumSlices() != 1 || platform.GetNumMipsInTail() != 0 ||
            platform.GetExtData() != 0 || platform.Mips.Length is < 1 or > 14) return 8;
        var format = texture.Format.ToString();
        var (dxgi, unit, block) = format switch
        {
            "PF_DXT1" => (texture.SRGB ? 72 : 71, 8, true),
            "PF_DXT3" => (texture.SRGB ? 75 : 74, 16, true),
            "PF_DXT5" => (texture.SRGB ? 78 : 77, 16, true),
            "PF_BC4" => (80, 8, true),
            "PF_BC5" => (83, 16, true),
            "PF_BC7" => (texture.SRGB ? 99 : 98, 16, true),
            "PF_B8G8R8A8" => (texture.SRGB ? 91 : 87, 4, false),
            "PF_R8G8B8A8" => (texture.SRGB ? 29 : 28, 4, false),
            _ => (0, 0, false)
        };
        if (dxgi == 0) return 9;
        int w=platform.Mips[0].SizeX,h=platform.Mips[0].SizeY;
        if (w is < 1 or > 8192 || h is < 1 or > 8192 ||
            platform.Mips.Length > System.Numerics.BitOperations.Log2((uint)Math.Max(w,h))+1) return 8;
        var levels=new List<byte[]>(platform.Mips.Length);
        long total=148;
        for(int i=0;i<platform.Mips.Length;i++)
        {
            var mip=platform.Mips[i];
            int x=Math.Max(1,w>>i),y=Math.Max(1,h>>i);
            if(mip.SizeX!=x || mip.SizeY!=y || mip.SizeZ!=1) return 8;
            int expected=block ? ((x+3)/4)*((y+3)/4)*unit : x*y*unit;
            total+=expected;
            if(total>Limit) return 8;
            // GetMip resolves the authored bulk payload (including supported
            // CUE4Parse mip providers), not a PNG preview.
            var data=texture.GetMip(i)?.BulkData?.Data;
            if(data is null || data.Length!=expected) return 10;
            levels.Add(data);
        }
        var header=new byte[148];
        void Put(int pos,uint value)=>BinaryPrimitives.WriteUInt32LittleEndian(header.AsSpan(pos,4),value);
        Put(0,0x20534444);Put(4,124);
        Put(8,0x1007u | (block?0x80000u:8u) | (levels.Count>1?0x20000u:0u));
        Put(12,(uint)h);Put(16,(uint)w);
        Put(20,(uint)(block?levels[0].Length:w*unit));Put(28,(uint)levels.Count);
        Put(76,32);Put(80,4);Put(84,0x30315844);
        Put(108,levels.Count>1?0x401008u:0x1000u);
        Put(128,(uint)dxgi);Put(132,3);Put(140,1);
        output.Write(header);
        foreach(var level in levels)output.Write(level);
        return 0;
    }
}
