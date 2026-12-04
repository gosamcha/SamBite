import {useState} from 'react';
export type Media={url:string;page_url:string;title:string;alt:string;artist:string;license:string;license_url:string;source_title:string};
export function TopicArt({title,image}:{title:string;image?:Media|null}){
 const[failed,setFailed]=useState(false);
 const hue=Array.from(title).reduce((n,c)=>(n*31+c.charCodeAt(0))%360,0);
 return image&&!failed?<img className="live-cover-photo" style={/\.svg/i.test(image.title)?{objectFit:'contain',background:'#f4f1f8',padding:20}:undefined} src={image.url} alt={image.alt} loading="lazy" referrerPolicy="no-referrer" onError={()=>setFailed(true)}/>:<div className="live-editorial-cover" aria-hidden="true" style={{background:`linear-gradient(135deg,hsl(${hue} 35% 88%),hsl(${(hue+45)%360} 48% 96%))`,color:`hsl(${hue} 25% 37%)`}}><span className="live-cover-orbit"/><span className="live-cover-word">{title.replace(/[?？]/g,'').slice(0,12)}</span><small>하나의 질문, 새로운 시선</small></div>
}
export function MediaCredit({image}:{image?:Media|null}){return image?<span className="live-media-credit"><a href={image.page_url} target="_blank" rel="noreferrer">{image.title}</a> · {image.artist} · <a href={image.license_url} target="_blank" rel="noreferrer">{image.license}</a></span>:null}
export function ReadingImage({image}:{image:Media}){
 const[failed,setFailed]=useState(false);
 return failed?null:<figure className="live-reading-image"><img src={image.url} alt={image.alt} loading="lazy" referrerPolicy="no-referrer" onError={()=>setFailed(true)}/><figcaption>관련 자료 · {image.source_title}<MediaCredit image={image}/></figcaption></figure>
}
