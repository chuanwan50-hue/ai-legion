import AppKit
import Foundation

let base = URL(fileURLWithPath: CommandLine.arguments[1])
let master = base.appendingPathComponent("Beavers.png")
guard let src = NSImage(contentsOf:master), let raster = src.cgImage(forProposedRect:nil,context:nil,hints:nil) else {fatalError("Missing Beavers.png")}
let dir = base.appendingPathComponent("AppIcon.iconset")
try FileManager.default.createDirectory(at:dir,withIntermediateDirectories:true)
let w=raster.width, h=raster.height
precondition(w==h)
let context = CGContext(data:nil,width:w,height:h,bitsPerComponent:8,bytesPerRow:w*4,space:CGColorSpace(name: CGColorSpace.sRGB)!,bitmapInfo:CGImageAlphaInfo.premultipliedLast.rawValue)!
context.draw(raster,in:CGRect(x:0,y:0,width:w,height:h))
let pixels=context.data!.assumingMemoryBound(to:UInt8.self)
// Only the edge-connected white canvas becomes transparent. Keep eye and tooth highlights.
func white(_ i:Int)->Bool {
 let k=4*i
 return pixels[k+3]>0 && min(pixels[k],pixels[k+1],pixels[k+2])>=232
}
var queue=[0]
var visited=[Bool](repeating:false,count:w*h)
var pos=0
while pos<queue.count {
 let i=queue[pos];pos+=1
 if visited[i] {continue}
 visited[i]=true
 if !white(i) {continue}
 let k=i*4
 for off in 0...3 { pixels[k+off]=0 }
 if i>0 && i%w != 0 {queue.append(i-1)}
 if (i+1)%w != 0 {queue.append(i+1)}
 if i>=w {queue.append(i-w)}
 if i+w<w*h {queue.append(i+w)}
}
// The studio shadow meets a white ground at the bottom. Preserve its
// darkness as alpha rather than leaving a pale fringe on dark menu bars.
for y in (h*89/100)..<h {
    for x in 0..<w {
        let k = (y*w+x)*4
        let r=Int(pixels[k]), g=Int(pixels[k+1]), b=Int(pixels[k+2])
        guard pixels[k+3]>0, r-b<55, b>54 else { continue }
        let amount = max(0,min(255, (232-g)*255/178))
        let white = 255-amount
        for c in 0...2 { pixels[k+c]=UInt8(max(0,Int(pixels[k+c])-white)) }
        pixels[k+3]=UInt8(amount)
    }
}
let art=context.makeImage()!
func png(_ size:Int, inset:CGFloat=0)->Data {
 let target=CGContext(data:nil,width:size,height:size,bitsPerComponent:8,bytesPerRow:size*4,space:CGColorSpace(name:CGColorSpace.sRGB)!,bitmapInfo:CGImageAlphaInfo.premultipliedLast.rawValue)!
 target.interpolationQuality = .high
 let margin=CGFloat(size)*inset
 target.draw(art,in:CGRect(x:0,y:0,width:size,height:size).insetBy(dx:margin,dy:margin))
 let result=NSBitmapImageRep(cgImage:target.makeImage()!)
 return result.representation(using:.png,properties:[:])!
}
for pts in [16,32,128,256,512] {
 for scale in 1...2 {
  let name="icon_\(pts)x\(pts)" + (scale==2 ? "@2x":"") + ".png"
  try png(pts*scale,inset:pts>=128 ? 0.042:0).write(to:dir.appendingPathComponent(name))
 }
}
try png(128).write(to:base.appendingPathComponent("Brand.png"))
let sizes=[16,20,24,32,40,48,64,128,256]
var ico=Data()
func add<T:FixedWidthInteger>(_ v:T){
 var le=v.littleEndian
 withUnsafeBytes(of:&le){ico.append(contentsOf:$0)}
}
add(UInt16(0));add(UInt16(1));add(UInt16(sizes.count))
var images=Data()
for n in sizes {
 let data=png(n)
 add(UInt8(truncatingIfNeeded:n));add(UInt8(truncatingIfNeeded:n));add(UInt16(0))
 add(UInt16(1));add(UInt16(32));add(UInt32(data.count));add(UInt32(6+sizes.count*16+images.count))
 images.append(data)
}
ico.append(images)
try ico.write(to:base.appendingPathComponent("AppIcon.ico"))
